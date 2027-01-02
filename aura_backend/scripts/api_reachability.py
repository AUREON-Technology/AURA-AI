"""Regenerate docs/guides/api-reachability.md: which HTTP routes have a client caller.

CLAUDE.md warns that "a backend endpoint shipping does not mean the client can reach it" -- this
codebase has repeatedly shipped a v3 route and left it with zero callers. This script makes that
checkable instead of anecdotal: it enumerates every route the production gateway mounts (the same
enumeration ``tests/security/test_route_auth.py`` uses) and searches the Flutter client
(``aura_client/lib``) and the admin console (``aura_admin``) for a string that builds that path.

The match is a heuristic, not a call graph. A route counts as called when some source line contains
its path after ``/api/vN``, with each ``{param}`` allowed to be a literal segment or a Dart/TS
interpolation (``$id``, ``${x.id}``), followed by a quote, ``?`` or end of string -- so ``/chat``
is not credited to a ``/chat/stream`` caller. A path assembled from several constants will be
missed; the doc says so, and a human confirms any "none" before acting on it.

Run from aura_backend/:  python scripts/api_reachability.py
"""

from __future__ import annotations

import os
import re
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
OUT = ROOT / "docs" / "guides" / "api-reachability.md"
CLIENT_DIRS = {"flutter": (ROOT / "aura_client" / "lib", (".dart",)),
               "admin": (ROOT / "aura_admin", (".ts", ".tsx")),
               "hostd": (ROOT / "aura_hostd", (".dart",))}
# Test code is not a caller (audit FSA-083): a Playwright spec or a daemon test that spells an API
# path proves nothing about the shipped app.
# Nor is the console's text: a hint on a form that spells a path calls nothing.
SKIP_PARTS = {"node_modules", ".next", "build", ".dart_tool", "test", "tests", "e2e", "integration_test", "i18n"}

#: What the heuristic cannot tell, stated in the document rather than guessed at (audit FSA-083).
METHOD_NOTE = (
    "The HTTP method is read from the text around each match (`method: 'POST'`, a verb passed as the "
    "first argument, `http.post(`, the admin console's `api(` default of GET and `stepUp.write(` always POST). A match whose method "
    "cannot be read credits every method on that path, so a `called` row can still rest on a caller "
    "of a different method; a match whose method is read credits only that method."
)

# Why a route with no caller has none -- decided by a person, kept here so a re-run keeps it.
# The first matching pattern wins. Anything uncalled and unlisted reads "untriaged", which is
# the signal to come and decide.
# A pattern ending in `$` explains exactly that route; one ending in `/` explains everything under
# it; any other explains the route and its own sub-resources (`/x`, `/x/...`), never a sibling that
# merely shares the spelling (`/xy`). See triage_note().
_DEFAULT_COMPANY = ("not needed by the console: it calls the same route per company, /admin/blueprint/{company}/...; this path is "
                    "the default company's alias, kept for scripts and for a console older than companies (ADR-086)")
TRIAGE = (
    ("/api/v3/integrations/github/callback", "server-only: OAuth redirect target, reached by the browser"),
    ("/api/v3/billing/fawry/notify", "server-only: Fawry's server notification (SaaS P1-D1)"),
    ("/api/v3/billing/paymob/notify", "server-only: Paymob's server callback"),
    ("/api/v3/billing/apple/notify", "server-only: App Store Server Notifications V2 (SaaS P1-D2)"),
    ("/api/v3/billing/google/notify", "server-only: Play RTDN via Pub/Sub push (SaaS P1-D2)"),
    ("/api/v3/public/plans$", "website-only: the public plans and prices page (aura_web/site/plans/assets/plans.js) reads it without a session; the app reads GET /plans"),
    ("/api/v3/chat$", "server-to-server: the non-streaming turn is for integrating systems (ADR-029 service keys, AR-6 structured output); the app streams via /chat/stream"),
    ("/api/v3/blueprint/{company}/ask", "server-to-server: a company's own server calls these with the service key made for it (ADR-097), so its staff ask from the company's own apps; no AURA app asks this way"),
    ("/api/v3/blueprint/", "server-to-server: a company's own application (ADR-086) calls these with its member's access token -- chat, stream, and the lists of the agents and tools it may use. AURA's phone app and console never act as a company member; the console manages companies under /admin/blueprint/ and /admin/companies"),
    ("/api/v3/chat/plan-feedback", "to wire: free-text feedback on a plan held by plan_mode review (ADR-047, row 51); the client's review screen only approves or walks away so far"),
    ("/api/v3/chat/runs", "to wire: server-run turns (ADR-072 WP-02) -- detach, follow, status and stop are backend-only until the cloud-session client work (WP-09); off by default behind AURA_SERVER_RUN_TURNS_ENABLED"),
    ("/api/v3/auth/desktop/", "to wire: desktop pairing flow (ADR-011), no caller in client or hostd yet"),

    ("/api/v3/agents/runs/{run_id}/status$", "not needed by the app: GET /agents/runs/{id} already carries stop_reason and the budget fields, and /logs carries status and terminal, so a third read would only repeat them"),
    ("/api/v3/agents/tasks", "to wire: the agent task gateway (ADR-043, roadmap rows 84/87/91) is backend-only; the client submits, polls, approves and cancels in its next step, with a client-generated idempotency key per submission"),
    ("/api/v3/usage", "to wire: usage dashboard API (ADR-043, roadmap row 72); the app's page for it went with the simpler Settings (2026-12-30)"),
    ("/api/v3/agents/pause", "not needed by the app: its Pause button went with the simpler Code (2026-12-30); a message sent to a running session steers it and Stop stops it"),
    ("/api/v3/agents/resume", "not needed by the app: see /agents/pause"),
    ("/api/v3/agents/runs", "not needed by the app: its run history reads GET /agents/runs/search, which lists the newest runs when the query is empty; the cursor-paged, filtered GET /agents/runs is for API callers"),
    ("/api/v3/host/status", "not needed by the app: the phone and web read connected, remote_control and roots from GET /host/folders; this adds only device_id, protocol and reachable, which no screen shows (api/engineering_ops.py)"),
    ("/api/v3/agents/{agent_id}/config", "not needed by the app: it has no page for custom agents since the simpler Library (2026-12-30), and saved ones keep working; PUT /config replaces the instruction, tools and risk ceiling in one call, for API users (api/agents.py)"),
    ("/api/v3/knowledge/graph", "not needed by the app: its page went with the simpler Library (2026-12-30); the graph itself still helps answers"),
    ("/api/v3/insights", "not needed by the app: only the Home page that no address opened showed insights, and it went with the simpler Library (2026-12-30)"),
    ("/api/v3/automation/analyze-email", "not needed by the app: the Automations page went with the simpler Library (2026-12-30)"),
    ("/api/v3/automation/analyze-issue", "not needed by the app: see /automation/analyze-email"),
    ("/api/v3/admin/connectors", _DEFAULT_COMPANY),
    ("/api/v3/admin/twin", _DEFAULT_COMPANY),
    ("/api/v3/admin/blueprints", _DEFAULT_COMPANY),
    ("/api/v3/admin/adaptation", _DEFAULT_COMPANY),
    ("/api/v3/admin/blueprint/{company}/twin", "to wire: the console starts a snapshot as a job and has no twin browser or diff yet (Track AP phase AP9); the VELVET runbook calls these by hand"),
    ("/api/v3/admin/blueprint/{company}/connectors", "to wire: the console has no button for removing, reading one or discovering a single connector (Track AP phase AP9); the VELVET runbook calls these by hand"),
    ("/api/v3/admin/blueprint/{company}/blueprints/{version}/evaluate$", "not needed by the console: it runs the evaluation as a background job, because the edge cuts this call at 300 seconds"),
    ("/api/v3/admin/blueprint/{company}/adaptation/jobs$", "to wire: the console follows the job it started and has no list of past jobs"),
    ("/api/v3/admin/companies/{slug}$", "not needed by the console: the Companies page reads the list, which carries the same fields"),
    ("/api/v3/blueprint/", "to wire: the company chat, agents and tools (ADR-086) are for the company's own system to call; no AURA app has a company screen yet (docs/plans/blueprint-companies_plan.md, out of scope)"),
    ("/api/v3/admin/learning/jobs", "to wire: the Models page starts a job and no page lists them; the Learning page's list went with its training file (docs/plans/own-egyptian-model_plan.md)"),
    ("/api/v3/admin/", "to wire: admin console page missing for this route"),
    ("/api/v3/learning/", "operator-only by design: Admin/Developer routes (api/learning.py) -- /log was locked down because an open one is a training-data poisoning inlet; the console drives learning through /admin/learning/* instead, so no app client should call these"),
    ("/api/v3/admin/jobs/", "not needed by the console: a legacy Celery AsyncResult poll, and no console action returns a Celery task id; the console's runInBackground polls /admin/operations/{id}"),
    ("/api/v3/cloud/sessions", "to wire: ADR-072 cloud sessions. WP-03 is the record only (off by default, AURA_CLOUD_SESSIONS_ENABLED); the phone's new-session sheet and session list come with the client work package once server-run turns (WP-02) exist (api/cloud_sessions.py)"),
    ("/api/v3/remote/", "to wire: the phone Engineer tab's Connected desktops screen (phone track of the IDE work; docs/superpowers/specs/2026-12-05-ide-remote-shared-contract.md). The desktop IDE calls accept/phones; the phone calls keys/desktops"),
    ("/api/v3/engineering/runs/", "to wire: one run and its file/diff for the phone's file view (same contract, section 5); the phone Engineer tab is being built against it"),
    ("/api/v3/notifications", "not needed by the app: it lists the inbox (and reads unread_count from that list), marks all read and deletes one; POST /notifications/{id}/read and GET /notifications/unread-count would repeat what the list and read-all already give (api/notifications.py)"),
    ("/api/v3/me/notification-settings", "to wire: which notification kinds are on; the app has no such setting (api/notifications.py)"),
    ("/api/v3/plans", "to wire: the plan catalogue (what each plan allows) for an upgrade screen; the app has no such list today (api/usage.py)"),
    ("/api/v3/chats/{chat_id}/messages", "to wire: reading, editing and deleting one message through the API; the app keeps its messages in its own database and syncs them (api/chats.py)"),
    ("/api/v3/feedback", "to wire: the app only posts a rating; listing one's own ratings has no screen (GET /feedback)"),
    ("/api/v3/turns/", "to wire: usage by turn id (read it later); the app already gets the same numbers inline on /chat and the stream's done frame"),
    ("/api/v3/chats", "to wire: the app lists, pins, archives and renames chats locally (Drift) today; no screen calls the server list or the pin/archive/title routes yet (api/chats.py)"),
    ("/api/v3/runtime", "to wire: whether the paired computer is connected and which device; the app learns it today from its own daemon's /status, and the phone and web only from /host/folders (aura_core/api/v3.py)"),
    ("/api/v3/agents/{agent_id}/schedules", "to wire: recurring schedules (KAN-289); the app has no page for agents since 2026-12-30. Nothing fires one yet; that is KAN-284 part 8c (api/agent_schedules.py)"),
    ("/api/v3/agents/{agent_ref}/tool-preapprovals", "to wire: the agent-setup screen will list, grant and revoke a standing tool approval per agent (WP-TL-03, ADR-077). The routes only store a record; nothing honours it until ADR-077 is accepted, so there is no screen yet (api/tool_preapprovals.py)"),
    ("/api/v3/approvals", "to wire: the app approves held tool calls through /chat (approval_ids) and keeps the pending ones only on the device that received them; no screen lists them, shows the history, or refuses one on the server yet (api/approvals.py)"),
    ("/api/v3/tools", "to wire: tool catalogue is not shown anywhere"),
    ("/api/v3/models/{model_id}$", "to wire: one model's capabilities; the app reads the whole list from GET /models and picks from it (api/models.py)"),
    ("/api/v3/workspaces", "client: team workspaces, plan, billing and shared chats are called from aura_client/lib/features/workspaces/data/workspaces_client.dart through AuraApiClient's string-built paths (SaaS P1-F2)"),
)

# Served to infrastructure or browsers rather than an app client; never "to wire".
INFRA = re.compile(r"^/(health|metrics|docs|redoc|openapi\.json)")


def routes() -> list[tuple[str, str]]:
    sys.path.insert(0, str(BACKEND))
    from fastapi import routing
    from fastapi.routing import APIWebSocketRoute

    # The gateway module reads TESTING at import. Set it only for that import and restore it:
    # tests/architecture/test_api_reachability.py calls this inside the pytest process, and a
    # leaked TESTING=True disables production-only validators for every test that runs after it.
    previous = os.environ.get("TESTING")
    os.environ["TESTING"] = "True"
    try:
        from aura_service import app
    finally:
        if previous is None:
            os.environ.pop("TESTING", None)
        else:
            os.environ["TESTING"] = previous

    found: set[tuple[str, str]] = set()
    for ctx in routing.iter_route_contexts(app.routes):
        original = ctx.original_route
        path = ctx.path or original.path
        if isinstance(original, APIWebSocketRoute):
            found.add(("WS", path))
            continue
        for method in getattr(original, "methods", None) or ():
            if method != "HEAD":
                found.add((method, path))
    return sorted(found, key=lambda r: (r[1], r[0]))


# A wrapper call left open at the end of a line (`await api(` -- the formatter put the argument on
# the next line) is carried onto that next line, so the matcher sees `api(\`/admin/...\`` as one call.
_OPEN_WRAPPER = re.compile(r"\b(?:api|stepUp\.write)(?:<.*>)?\(\s*$")


# The console's Project Factory pages build every path on `companyBase(company)`
# (aura_admin/src/lib/adaptation.ts), kept in a `base` variable. Read both as the prefix they stand for.
_COMPANY_BASE = "/api/v3/admin/blueprint/${company}"
_COMPANY_CALL = re.compile(r"\$\{companyBase\([^)]*\)\}")


_VERBS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# A verb written as data next to a call: `method: 'POST'`, or `_call('POST', path)`.
_VERB_DATA = re.compile(r"(?:method\s*:\s*|\(\s*)[\"'](GET|POST|PUT|PATCH|DELETE)[\"']")
# A verb written as a method of an HTTP client object. Only names that are HTTP clients: a bare
# `.get(` is also `headers.get(` and `Map.get(`.
_VERB_CALL = re.compile(r"\b(?:http|client|_client|_http|dio|axios)\.(get|post|put|patch|delete)\(")
_BEFORE, _AFTER = 3, 6


def infer_method(lines: list[str], index: int) -> str | None:
    """The HTTP method of the call whose path is on ``lines[index]``, or None when it cannot be read.

    The nearest verb within a few lines wins (a call's options follow its path, an earlier call's
    end precedes it). The admin console's `api(` wrapper means GET when no verb is given.
    """
    best: tuple[int, str] | None = None
    for j in range(max(0, index - _BEFORE), min(len(lines), index + _AFTER + 1)):
        for m in _VERB_DATA.finditer(lines[j]):
            cand = (abs(j - index) + (0.5 if j > index else 0), m.group(1))
            if best is None or cand < best:
                best = cand
        for m in _VERB_CALL.finditer(lines[j]):
            cand = (abs(j - index) + (0.5 if j > index else 0), m.group(1).upper())
            if best is None or cand < best:
                best = cand
    if best is not None:
        return best[1]
    # `stepUp.write(path, body)` is the control center's write helper: it always POSTs
    # (aura_admin/src/lib/control.ts). Plain `api(path)` is a GET unless it says otherwise.
    if re.search(r"\bstepUp\.write(?:<.*>)?\(", lines[index]):
        return "POST"
    if re.search(r"\bapi(?:<.*>)?\(", lines[index]):
        return "GET"
    return None


def scan_tree(base: Path, exts: tuple[str, ...], *, root: Path = ROOT) -> list[tuple[str, int, str, str | None]]:
    """`(repo-relative file, line number, text, method)` for every line that could hold a path."""
    out: list[tuple[str, int, str, str | None]] = []
    if not base.is_dir():
        return out
    # rglob order is filesystem-dependent; sorted keeps the committed matrix identical on every OS.
    for path in sorted(base.rglob("*")):
        # Parts below the scanned tree only: a checkout living under `/…/tests/` is not test code.
        if path.suffix not in exts or SKIP_PARTS & set(path.relative_to(base).parts):
            continue
        rel = path.relative_to(root).as_posix()
        carry = ""
        raw = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        names_base = any("base = companyBase(" in line for line in raw)
        for i, line in enumerate(raw, 1):
            line = _COMPANY_CALL.sub(lambda _: _COMPANY_BASE, line)
            if names_base:
                line = line.replace("${base}", _COMPANY_BASE)
            text = carry + line.lstrip() if carry else line
            carry = "api(" if _OPEN_WRAPPER.search(line) else ""
            if "/" in text:
                out.append((rel, i, text, infer_method(raw, i - 1)))
    return out


def triage_note(path: str) -> str:
    """Why an uncalled route has no caller, from TRIAGE, or `untriaged`."""
    for pattern, why in TRIAGE:
        if pattern.endswith("$"):
            matched = path == pattern[:-1]
        elif pattern.endswith("/"):
            matched = path.startswith(pattern)
        else:
            matched = path == pattern or path.startswith(pattern + "/")
        if matched:
            return why
    return "untriaged"


def sources() -> dict[str, list[tuple[str, int, str, str | None]]]:
    return {name: scan_tree(base, exts) for name, (base, exts) in CLIENT_DIRS.items()}


# A path ends at a quote, a literal query string, end of line, or an interpolated query suffix
# (the admin console's `/admin/audit${query}`).
_END = r"(?=['\"`?]|$|\$\{?\w*[qQ]uery)"
_INTERP = r"(?:\$\{[^}]+\}|\$[A-Za-z_]\w*)"
# A whole path counts only on an API base: the literal `/api/vN`; an interpolated base such as
# `$_baseUrl` / `${backend}` that the file resolves elsewhere; or the admin console's `api(...)`
# wrapper (`aura_admin/src/lib/api.ts` prepends `/api/v3` to the path it is given), and its
# control-center `stepUp.write(...)` (`aura_admin/src/lib/control.ts`), which hands the path to
# `api(...)` with the step-up header. A bare
# `'/chat'` is a UI route (go_router, Next.js) and used to credit `/api/v3/chat` (audit FSA-083).
_WRAPPER = r"\b(?:api|stepUp\.write)(?:<.*>)?\(\s*[\"'`]"
_BASE = rf"(?:/api/v\d+|{_INTERP}|{_WRAPPER})"


def _segments(path: str) -> list[str]:
    tail = re.sub(r"^/api/v\d+", "", path)
    return [s for s in tail.strip("/").split("/") if s]


def _join(segs: list[str], *, literal_params: bool) -> str:
    param = rf"(?:{_INTERP}|[^/'\"\s?]+)" if literal_params else _INTERP
    return "/" + "/".join(param if s.startswith("{") else re.escape(s) for s in segs)


def matchers(path: str) -> list[tuple[re.Pattern[str], re.Pattern[str] | None]]:
    """(whole-path) or (base-prefix, relative-suffix) pairs that must both appear in one file.

    Clients build URLs two ways: the whole path in one string, or a ``_baseUrl`` ending at some
    prefix plus a relative suffix elsewhere in the same file. In the split form a parameter in
    the suffix must be an interpolation, or ``'/'+anything`` would credit every route.
    """
    segs = _segments(path)
    if not segs:
        return []
    out = [(re.compile(_BASE + _join(segs, literal_params=True) + _END), None)]
    for k in range(1, len(segs)):
        prefix = segs[:k]
        if any(s.startswith("{") for s in prefix):
            break
        out.append((re.compile(_join(prefix, literal_params=False) + _END),
                    re.compile(_join(segs[k:], literal_params=False) + _END)))
    # A helper that builds the part up to and including a parameter (`_ws(id)` returning
    # `/api/v3/workspaces/${id}`) and call sites that append the rest to its result
    # (`${_ws(id)}/members`). The helper's line is the base; the suffix must follow an interpolation.
    for k in range(1, len(segs)):
        if not segs[k - 1].startswith("{") or any(s.startswith("{") for s in segs[: k - 1]):
            continue
        out.append((re.compile(_BASE + _join(segs[:k], literal_params=True) + r"['\"`]"),
                    re.compile(_INTERP + _join(segs[k:], literal_params=False) + _END)))
    return out


def render() -> tuple[str, Counter]:
    src = sources()
    rows, counts = [], Counter()
    for method, path in routes():
        pats = matchers(path)
        callers = {}
        for name, lines in src.items():
            by_file: dict[str, list[tuple[int, str, str | None]]] = {}
            for f, n, text, verb in lines:
                by_file.setdefault(f, []).append((n, text, verb))
            hits = []

            def counts_for(verb: str | None) -> bool:
                """A match with no readable method credits every method; WS has none to compare."""
                return verb is None or method == "WS" or verb == method

            for f, flines in by_file.items():
                for whole_or_base, suffix in pats:
                    base_hits = [(n, v) for n, t, v in flines if whole_or_base.search(t)]
                    if not base_hits:
                        continue
                    if suffix is None:
                        credited = [n for n, v in base_hits if counts_for(v)]
                        if credited:
                            hits += [f"`{f}:{n}`" for n in credited]
                            break
                        continue
                    suffix_hits = [n for n, t, v in flines if suffix.search(t) and counts_for(v)]
                    if suffix_hits:
                        hits += [f"`{f}:{n}`" for n in suffix_hits]
                        break
            callers[name] = ", ".join(hits[:2]) + (f" (+{len(hits) - 2})" if len(hits) > 2 else "")
        if INFRA.match(path):
            status = "infra"
        elif any(callers.values()):
            status = "called"
        else:
            status = "none"
        counts[status] += 1
        note = triage_note(path) if status == "none" else ""
        rows.append(
            f"| {method} | `{path}` | {callers['flutter'] or '—'} | {callers['admin'] or '—'} "
            f"| {callers['hostd'] or '—'} | {status} | {note} |"
        )

    text = (
        "# API reachability\n\n"
        "<!-- generated by aura_backend/scripts/api_reachability.py; re-run it, don't hand-edit -->\n\n"
        "Every route the production gateway (`aura_service.app`) mounts, and where the Flutter client "
        "(`aura_client/lib`), the admin console (`aura_admin`) or the desktop daemon (`aura_hostd`) "
        "builds its path. Generated by a "
        "string heuristic, not a call graph: a path assembled from several constants reads as "
        "`none`, so confirm a `none` by hand before wiring or removing it. `infra` routes serve "
        "probes, Prometheus or API docs, not an app client. " + METHOD_NOTE + "\n\n"
        f"**Totals:** {sum(counts.values())} routes — {counts['called']} called, "
        f"{counts['none']} with no caller found, {counts['infra']} infrastructure.\n\n"
        "| Method | Path | Flutter caller | Admin caller | hostd caller | Status | Triage |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"
    )
    return text, counts


def main() -> int:
    text, counts = render()
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {dict(counts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
