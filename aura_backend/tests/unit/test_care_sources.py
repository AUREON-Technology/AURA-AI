"""Where system care looks, against stand-ins for Railway, GitHub and AURA's health that page as the real ones do."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from aura_core.adapters import care_sources
from aura_core.adapters.care_sources import GitHubChecks, GitHubTree, HealthProbe, RailwayLogs, RailwayRequests
from aura_core.domain.care import FaultKind
from aura_core.domain.errors import DependencyUnavailableError, ValidationError

END = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
SINCE = END - timedelta(hours=1)


def iso(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


class Railway:
    """The queries system care sends, answered from rows kept here: the newest ``beforeLimit`` rows after
    ``beforeDate`` and up to ``anchorDate``, oldest first."""

    def __init__(self) -> None:
        self.logs: list[dict] = []
        self.requests: dict[str, list[dict]] = {}
        self.deployments: list[dict] = []
        self.sent: list[str] = []
        self.headers: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        query, args = body["query"], body.get("variables") or {}
        self.sent.append(query)
        self.headers.append(request.headers["Project-Access-Token"])
        if "projectToken" in query:
            return self._ok({"projectToken": {"projectId": "p", "environmentId": "e", "project": {}, "environment": {}}})
        if "serviceInstances" in query:
            return self._ok({"environment": {"serviceInstances": {"edges": [
                {"node": {"serviceId": "s1", "serviceName": "AURA-AI", "domains": {"customDomains": [{"domain": "x"}]}}},
                {"node": {"serviceId": "s2", "serviceName": "Postgres", "domains": {}}}]}}})
        if "deployments(" in query:
            return self._ok({"deployments": {"edges": [{"node": d} for d in self.deployments]}})
        rows = self.logs if "environmentLogs" in query else self.requests.get(args["deploymentId"], [])
        held = sorted((r for r in rows if args["from"] <= r["timestamp"] <= args["to"]), key=lambda r: r["timestamp"])
        return self._ok({"environmentLogs" if "environmentLogs" in query else "httpLogs": held[-args["limit"]:]})

    @staticmethod
    def _ok(data: dict) -> httpx.Response:
        return httpx.Response(200, json={"data": data})


@pytest.fixture
def railway() -> Railway:
    return Railway()


def line(at: datetime, message: str, *, service: str = "s1", severity: str = "error", **attributes: str) -> dict:
    return {"timestamp": iso(at), "message": message, "severity": severity, "tags": {"serviceId": service},
            "attributes": [{"key": k, "value": json.dumps(v)} for k, v in attributes.items()]}


class TestRailwayLogs:
    async def test_every_line_is_read_once_across_pages(self, railway) -> None:
        railway.logs = [line(SINCE + timedelta(seconds=2 * i + 1), f"line {i}") for i in range(1300)]
        reading = await RailwayLogs("t", transport=httpx.MockTransport(railway)).read(SINCE, END)
        assert sorted(int(o.text[5:]) for o in reading.observations) == list(range(1300))
        assert reading.complete

    async def test_the_end_of_one_look_is_not_read_again_by_the_next(self, railway) -> None:
        railway.logs = [line(SINCE, "last time"), line(END, "this time")]
        reading = await RailwayLogs("t", transport=httpx.MockTransport(railway)).read(SINCE, END)
        assert [o.text for o in reading.observations] == ["this time"]

    async def test_more_than_one_look_may_hold_is_said(self, railway, monkeypatch) -> None:
        monkeypatch.setattr(care_sources, "_MAX_ROWS", 600)
        railway.logs = [line(SINCE + timedelta(seconds=i + 1), f"line {i}") for i in range(2000)]
        assert not (await RailwayLogs("t", transport=httpx.MockTransport(railway)).read(SINCE, END)).complete

    async def test_a_full_page_of_one_instant_ends(self, railway) -> None:
        railway.logs = [line(END, f"line {i}") for i in range(900)]
        reading = await RailwayLogs("t", transport=httpx.MockTransport(railway)).read(SINCE, END)
        assert len(reading.observations) == 500 and not reading.complete

    async def test_a_json_line_brings_its_own_level_logger_and_trace(self, railway) -> None:
        raw = json.dumps({"level": "WARNING", "logger": "aura.b", "message": "raw", "exception": "T"})
        railway.logs = [
            line(END, "parsed", level="ERROR", logger="aura.a", exception="Traceback"),
            line(END, raw), line(END, "LOG:  plain", service="s2", level="error"), line(END, "gone", service="s9")]
        found = (await RailwayLogs("t", transport=httpx.MockTransport(railway)).read(SINCE, END)).observations
        assert [(o.service, o.text, o.level, o.logger, o.exception) for o in found] == [
            ("AURA-AI", "parsed", "ERROR", "aura.a", "Traceback"), ("AURA-AI", "raw", "WARNING", "aura.b", "T"),
            ("Postgres", "LOG:  plain", "", "", ""), ("unknown", "gone", "", "", "")]
        assert {o.label for o in found} == {"error"}

    async def test_only_queries_are_sent(self, railway) -> None:
        for source in (RailwayLogs, RailwayRequests):
            await source("the-token", transport=httpx.MockTransport(railway)).read(SINCE, END)
        assert railway.sent and all(q.lstrip().startswith(("query", "{")) for q in railway.sent)
        assert set(railway.headers) == {"the-token"}
        with pytest.raises(ValidationError):
            await care_sources._read("t", "mutation { x }", {}, httpx.MockTransport(railway))

    async def test_an_error_names_no_vendor_text(self) -> None:
        refused = httpx.MockTransport(lambda r: httpx.Response(500, text="secret detail"))
        with pytest.raises(DependencyUnavailableError) as error:
            await RailwayLogs("t", transport=refused).read(SINCE, END)
        assert "secret" not in str(error.value.to_dict())


class TestRailwayRequests:
    async def test_every_deployment_that_served_in_the_window_is_read(self, railway) -> None:
        def deployed(name: str, hours_ago: float, status: str = "REMOVED") -> dict:
            return {"id": name, "status": status, "createdAt": iso(END - timedelta(hours=hours_ago))}

        railway.deployments = [deployed("live", 0.2, "SUCCESS"), deployed("broken", 0.5, "FAILED"),
                               deployed("before", 5), deployed("old", 9)]
        for name in ("live", "broken", "before", "old"):
            railway.requests[name] = [{"timestamp": iso(END), "method": "GET", "path": f"/{name}", "httpStatus": 500,
                                       "requestId": name}]
        found = (await RailwayRequests("t", transport=httpx.MockTransport(railway)).read(SINCE, END)).observations
        assert [(o.service, o.path, o.status, o.kind) for o in found] == [
            ("AURA-AI", "/live", 500, FaultKind.REQUEST), ("AURA-AI", "/before", 500, FaultKind.REQUEST)]

    async def test_two_requests_in_the_same_instant_both_count(self, railway) -> None:
        railway.deployments = [{"id": "d", "status": "SUCCESS", "createdAt": iso(SINCE)}]
        railway.requests["d"] = [{"timestamp": iso(END), "method": "GET", "path": "/", "httpStatus": 404, "requestId": i}
                                 for i in ("a", "b")]
        assert len((await RailwayRequests("t", transport=httpx.MockTransport(railway)).read(SINCE, END)).observations) == 2


def github(answer) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.github.com" and "authorization" not in request.headers
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)
    return httpx.MockTransport(handle)


class TestGitHub:
    async def test_the_newest_run_of_each_check_decides(self) -> None:
        def run(name: str, conclusion: str) -> dict:
            return {"path": f".github/workflows/{name}.yml", "conclusion": conclusion, "display_title": "Mona's fix",
                    "run_started_at": "2027-01-01T02:10:00Z"}

        runs = [run("backend-ci", "failure"), run("client-ci", "success"), run("client-ci", "failure"),
                run("admin-ci", "cancelled"), run("backend-ci", "success")]
        found = (await GitHubChecks("o/r", transport=github({"workflow_runs": runs})).read(SINCE, END)).observations
        assert [(o.text, o.at, o.ran_at) for o in found] == [
            ("the check backend-ci fails on main", END, datetime(2027, 1, 1, 2, 10, tzinfo=timezone.utc))]

    async def test_the_files_of_a_commit(self) -> None:
        tree = {"tree": [{"path": "a.py", "type": "blob", "sha": "1"}, {"path": "b", "type": "tree", "sha": "2"}]}
        assert await GitHubTree("o/r", transport=github(tree)).files("abcdef1") == {"a.py": "1"}
        with pytest.raises(DependencyUnavailableError):
            await GitHubTree("o/r", transport=github({**tree, "truncated": True})).files("abcdef1")
        with pytest.raises(ValidationError):
            await GitHubTree("o/r", transport=github(tree)).files("main/../x")

    async def test_a_refusal_is_an_error_and_a_bad_name_never_leaves(self) -> None:
        with pytest.raises(DependencyUnavailableError):
            await GitHubChecks("o/r", transport=github(httpx.Response(403, text="rate limit"))).read(SINCE, END)
        with pytest.raises(ValidationError):
            GitHubChecks("https://evil.example/x/y")


class TestHealth:
    def _probe(self, answers: dict[str, httpx.Response | None]) -> HealthProbe:
        def handle(request: httpx.Request) -> httpx.Response:
            answer = answers.get(request.url.path)
            if answer is None:
                raise httpx.ConnectError("refused")
            return answer
        return HealthProbe("https://api.example.com/", transport=httpx.MockTransport(handle))

    async def test_ready(self) -> None:
        assert (await self._probe({"/health/ready": httpx.Response(200, json={})}).read(SINCE, END)).observations == ()

    async def test_what_holds_it_back_is_named(self) -> None:
        body = {"healthy": False, "providers": {"groq": {"healthy": True}, "claude1": {"healthy": False}},
                "checks": {"schema_ready": {"healthy": False, "detail": "mona"}, "Bad Name": {"healthy": False}}}
        found = (await self._probe({"/health/ready": httpx.Response(503, json=body)}).read(SINCE, END)).observations
        assert [(o.text, o.level) for o in found] == [
            ("schema ready is not healthy", "error"), ("claude1 is not healthy", "error")]

    async def test_no_answer_at_all_is_critical_and_a_slow_ready_is_not(self) -> None:
        down = self._probe({})
        assert await down.alive() is False
        assert [o.level for o in (await down.read(SINCE, END)).observations] == ["critical"]
        alive = self._probe({"/health/live": httpx.Response(200)})
        assert [o.level for o in (await alive.read(SINCE, END)).observations] == ["error"]
