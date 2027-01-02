"""Where a system care run looks: the platform's logs and failed requests, GitHub's checks and AURA's health.

Every source only reads. ``RailwayLogs`` and ``RailwayRequests`` send the queries below and nothing else: a Railway
project token can also change the project (the platform offers no read-only one), so ``_read`` refuses any text
that is not a query. ``GitHubChecks`` and ``GitHubTree`` read a public repository and send no key.

What they return is raw and may hold anyone's words. ``care/findings.py`` cleans it before anything is stored, and no
error raised here carries a vendor's text.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from ..domain.care import FaultKind, Observation, SourceReading
from ..domain.errors import DependencyUnavailableError, ValidationError
from .railway_platform import _DEPLOYMENTS_QUERY, _graphql, _parse_time, railway_scope

__all__ = ["GitHubChecks", "GitHubTree", "HealthProbe", "RailwayLogs", "RailwayRequests"]

_PAGE = 500
#: At most this many lines in one look. What is over it is not counted, and the run says so.
_MAX_ROWS = 10_000
_GITHUB = "https://api.github.com"
_TIMEOUT_S = 20.0
_REPO = re.compile(r"^[\w.\-]+/[\w.\-]+$")
_SHA = re.compile(r"^[0-9a-f]{7,40}$")

# Argument names as the platform's own command line uses them: ``beforeDate`` is where a range starts, ``anchorDate``
# where it ends, and ``beforeLimit`` how many of the newest lines to return.
_LOGS = """query($environmentId: String!, $filter: String, $limit: Int, $from: String, $to: String) {
  environmentLogs(environmentId: $environmentId, filter: $filter, beforeLimit: $limit, beforeDate: $from,
                  anchorDate: $to, afterDate: $to, afterLimit: 0) {
    timestamp message severity attributes { key value } tags { serviceId }
  }
}"""
_REQUESTS = """query($deploymentId: String!, $filter: String, $limit: Int!, $from: String, $to: String) {
  httpLogs(deploymentId: $deploymentId, filter: $filter, beforeLimit: $limit, beforeDate: $from, anchorDate: $to) {
    timestamp method path httpStatus requestId
  }
}"""
_SERVICES = """query($environmentId: String!) {
  environment(id: $environmentId) { serviceInstances { edges { node {
    serviceId serviceName domains { serviceDomains { domain } customDomains { domain } }
  } } } }
}"""


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


async def _read(token: str, query: str, variables: Mapping[str, Any], transport: Any) -> Mapping[str, Any]:
    if not query.lstrip().startswith("query"):
        raise ValidationError("system care only reads")
    return await _graphql(token, query, variables, transport=transport)


async def _pages(fetch: Any, since: datetime, until: datetime) -> tuple[list[dict[str, Any]], bool]:
    """Every row between the two times, newest page first, each row once. ``False`` when it stopped early."""
    rows: list[dict[str, Any]] = []
    end, seen = until, set()
    while len(rows) < _MAX_ROWS:
        page = [r for r in await fetch(_iso(since), _iso(end)) if isinstance(r, dict)]
        fresh, oldest = 0, end
        for row in page:
            at = _parse_time(row.get("timestamp"))
            if at is None:
                continue
            oldest = min(oldest, at)
            key = (row.get("timestamp"), row.get("requestId"), row.get("message"), json.dumps(row.get("tags")))
            if key not in seen and since < at <= until:
                seen.add(key)
                rows.append({**row, "_at": at})
                fresh += 1
        if len(page) < _PAGE:
            return rows, True
        if not fresh:  # a full page of one instant: going on would ask for the same page again
            return rows, False
        end = oldest
    return rows, False


class _Railway:
    """The token names its project and its environment, so nothing else has to be set."""

    def __init__(self, token: str, *, transport: Any = None) -> None:
        self._token = token
        self._transport = transport

    async def _services(self, environment_id: str) -> list[dict[str, Any]]:
        data = await _read(self._token, _SERVICES, {"environmentId": environment_id}, self._transport)
        edges = (((data.get("environment") or {}).get("serviceInstances") or {}).get("edges")) or []
        return [(e or {}).get("node") or {} for e in edges]


def _attribute(attributes: Any, key: str) -> str:
    """A field of a JSON log line, which the platform hands back as JSON text."""
    for item in attributes or []:
        if isinstance(item, dict) and item.get("key") == key:
            value = item.get("value")
            if isinstance(value, str) and value[:1] in "\"{[":
                try:
                    value = json.loads(value)
                except ValueError:
                    pass
            return value if isinstance(value, str) else ""
    return ""


class RailwayLogs(_Railway):
    """Lines the platform labels warning or error. Each line's real level is worked out later."""

    name = "logs"

    async def read(self, since: datetime, until: datetime) -> SourceReading:
        environment_id = (await railway_scope(self._token, transport=self._transport)).environment_id
        names = {s.get("serviceId"): str(s.get("serviceName") or "") for s in await self._services(environment_id)}

        async def fetch(start: str, end: str) -> Sequence[Any]:
            data = await _read(self._token, _LOGS, {
                "environmentId": environment_id, "filter": "@level:warn OR @level:error", "limit": _PAGE,
                "from": start, "to": end}, self._transport)
            return data.get("environmentLogs") or []

        rows, complete = await _pages(fetch, since, until)
        found = []
        for row in rows:
            message, attributes = str(row.get("message") or ""), row.get("attributes")
            fields: Mapping[str, Any] = {}
            if message.lstrip().startswith("{"):
                try:
                    fields = json.loads(message)
                except ValueError:
                    fields = {}
            if not isinstance(fields, dict):
                fields = {}

            def field(key: str) -> str:
                value = fields.get(key)
                return value if isinstance(value, str) else _attribute(attributes, key)

            # A JSON line's own level. Without a logger it is the platform's label under the same name.
            own = str(fields.get("level") or "") or (field("level") if field("logger") else "")
            found.append(Observation(
                kind=FaultKind.LOG, service=names.get((row.get("tags") or {}).get("serviceId")) or "unknown",
                at=row["_at"], text=str(fields.get("message") or message), logger=field("logger"),
                level=own, label=str(row.get("severity") or ""), exception=field("exception")))
        return SourceReading(tuple(found), complete)


class RailwayRequests(_Railway):
    """Requests the platform's edge saw answered with 400 or more, for every service with a public address."""

    name = "requests"

    async def read(self, since: datetime, until: datetime) -> SourceReading:
        scope = await railway_scope(self._token, transport=self._transport)
        found: list[Observation] = []
        complete = True
        for service in await self._services(scope.environment_id):
            domains = service.get("domains") or {}
            if not (domains.get("serviceDomains") or domains.get("customDomains")):
                continue
            for deployment in await self._deployments(scope, str(service.get("serviceId") or ""), since, until):

                async def fetch(start: str, end: str, deployment: str = deployment) -> Sequence[Any]:
                    data = await _read(self._token, _REQUESTS, {
                        "deploymentId": deployment, "filter": "@httpStatus:>=400", "limit": _PAGE,
                        "from": start, "to": end}, self._transport)
                    return data.get("httpLogs") or []

                rows, whole = await _pages(fetch, since, until)
                complete = complete and whole
                found += [Observation(
                    kind=FaultKind.REQUEST, service=str(service.get("serviceName") or "unknown"), at=row["_at"],
                    method=str(row.get("method") or ""), path=str(row.get("path") or ""),
                    status=int(row.get("httpStatus") or 0)) for row in rows]
        return SourceReading(tuple(found), complete)

    async def _deployments(self, scope: Any, service_id: str, since: datetime, until: datetime) -> list[str]:
        """The deployments that served this service between the two times: every one started in between, and the one
        before them."""
        data = await _read(self._token, _DEPLOYMENTS_QUERY, {
            "input": {"projectId": scope.project_id, "environmentId": scope.environment_id, "serviceId": service_id},
            "first": 20}, self._transport)
        found: list[str] = []
        for edge in ((data.get("deployments") or {}).get("edges")) or []:
            node = (edge or {}).get("node") or {}
            started = _parse_time(node.get("createdAt"))
            # One that failed or was skipped served nobody, so it does not end the search for the one before.
            if started is None or started > until or node.get("status") in ("FAILED", "SKIPPED"):
                continue
            found.append(str(node.get("id") or ""))
            if started <= since:
                break
        return [d for d in found if d]


async def _get_json(url: str, params: Mapping[str, str], transport: Any, what: str) -> Any:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_S, transport=transport, follow_redirects=False) as client:
            response = await client.get(url, params=dict(params), headers={
                "Accept": "application/vnd.github+json", "User-Agent": "aura-system-care"})
    except httpx.HTTPError:
        raise DependencyUnavailableError(f"{what} did not answer", dependency="github") from None
    if response.status_code != 200:
        raise DependencyUnavailableError(f"{what} answered {response.status_code}", dependency="github")
    try:
        return response.json()
    except ValueError:
        raise DependencyUnavailableError(f"{what} sent no JSON", dependency="github") from None


def _repo(name: str) -> str:
    if not _REPO.match(name):
        raise ValidationError("a repository is owner/name")
    return name


class GitHubChecks:
    """The newest finished run of each workflow on the main branch. One that failed is a fault until it passes."""

    name = "checks"

    def __init__(self, repo: str, *, transport: Any = None) -> None:
        self._repo = _repo(repo)
        self._transport = transport

    async def read(self, since: datetime, until: datetime) -> SourceReading:
        data = await _get_json(f"{_GITHUB}/repos/{self._repo}/actions/runs",
                               {"branch": "main", "status": "completed", "per_page": "100"}, self._transport, "GitHub")
        newest: dict[str, Mapping[str, Any]] = {}
        for run in (data.get("workflow_runs") or []) if isinstance(data, dict) else []:
            newest.setdefault(str(run.get("path") or ""), run)
        found = []
        for path, run in newest.items():
            name = re.search(r"([\w\-]{1,60})\.ya?ml", path)
            if name and run.get("conclusion") in ("failure", "timed_out", "startup_failure"):
                found.append(Observation(
                    kind=FaultKind.CHECK, service="GitHub", at=until,
                    text=f"the check {name.group(1)} fails on main",
                    ran_at=_parse_time(run.get("run_started_at") or run.get("created_at"))))
        # Seen now, whenever it ran: a check that was not run again is still failing.
        return SourceReading(tuple(found))


class GitHubTree:
    """The files of one commit, as path to content hash, for the map."""

    def __init__(self, repo: str, *, transport: Any = None) -> None:
        self._repo = _repo(repo)
        self._transport = transport

    async def files(self, commit: str) -> dict[str, str]:
        if not _SHA.match(commit):
            raise ValidationError("not a commit")
        data = await _get_json(f"{_GITHUB}/repos/{self._repo}/git/trees/{commit}", {"recursive": "1"}, self._transport,
                               "GitHub")
        if not isinstance(data, dict) or data.get("truncated"):
            raise DependencyUnavailableError("GitHub sent part of the file list", dependency="github")
        return {str(e["path"]): str(e["sha"]) for e in data.get("tree") or []
                if isinstance(e, dict) and e.get("type") == "blob" and e.get("path") and e.get("sha")}


class HealthProbe:
    """AURA's own health addresses, asked from outside it."""

    name = "health"

    def __init__(self, base_url: str, *, transport: Any = None) -> None:
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def _status(self, path: str) -> tuple[int, Any]:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=10.0, transport=self._transport, follow_redirects=False) as client:
                response = await client.get(self._base + path)
                body = response.json() if path.endswith("ready") else None
                return response.status_code, body
        except (httpx.HTTPError, ValueError):
            return 0, None

    async def alive(self) -> bool:
        return (await self._status("/health/live"))[0] == 200

    async def read(self, since: datetime, until: datetime) -> SourceReading:
        status, body = await self._status("/health/ready")
        if status == 200:
            return SourceReading()
        if status == 0 and not await self.alive():
            return SourceReading((Observation(
                kind=FaultKind.HEALTH, service="AURA-AI", at=until, text="AURA's server does not answer",
                level="critical"),))
        body = body if isinstance(body, dict) else {}
        # One line for each dependency that holds the server back; a provider is one of several, so it is named too.
        unwell = [str(name) for group in ("checks", "dependencies", "providers")
                  for name, state in (body.get(group) or {}).items()
                  if isinstance(state, dict) and state.get("healthy") is False]
        found = [Observation(kind=FaultKind.HEALTH, service="AURA-AI", at=until, level="error",
                             text=f"{name.replace('_', ' ')} is not healthy")
                 for name in dict.fromkeys(unwell) if re.fullmatch(r"[a-z][a-z0-9_]{1,39}", name)]
        return SourceReading(tuple(found) or (Observation(
            kind=FaultKind.HEALTH, service="AURA-AI", at=until, text="AURA's server is not ready", level="error"),))
