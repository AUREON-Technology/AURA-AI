"""``include_tool_trace``: opt-in exposure of tool-step arguments on ``POST /chat``.

Arguments are user data, so the default response must stay exactly as it was; the trace appears only
when the caller asks, and it names the tool and arguments of each planned tool step.
"""

from __future__ import annotations

import asyncio

import pytest

from aura_core.domain.identifiers import UserId

from .test_acceptance_criteria import USER, _ready, _step


class TestToolTrace:
    @pytest.fixture
    def client(self):
        from fastapi.testclient import TestClient

        from aura_core.api import Principal, build_app
        from aura_core.domain.errors import AuthenticationError

        container, _ = asyncio.run(_ready(_step("s1", "probe_login", "login"), _step("s2", "probe_login", "401")))

        async def authenticator(request):
            if request.headers.get("authorization") != f"Bearer {USER.value}":
                raise AuthenticationError("unknown principal")
            return Principal(user_id=USER, email="a@example.com", email_verified=True)

        with TestClient(build_app(container, authenticator=authenticator)) as c:
            yield c

    HEADERS = {"Authorization": f"Bearer {USER.value}"}

    def test_default_response_has_no_trace_and_no_arguments(self, client) -> None:
        body = client.post("/api/v3/chat", headers=self.HEADERS, json={"message": "verify", "plan": True}).json()
        assert "tool_trace" not in body
        assert all("arguments" not in step for step in body["plan"])     # the plan summary never carried them

    def test_opt_in_returns_each_tool_step_with_its_arguments(self, client) -> None:
        r = client.post("/api/v3/chat", headers=self.HEADERS,
                        json={"message": "verify", "plan": True, "include_tool_trace": True})
        assert r.status_code == 200, r.text
        trace = r.json()["tool_trace"]
        assert [(t["tool"], t["arguments"]) for t in trace] == [("probe_login", {"target": "login"}),
                                                               ("probe_login", {"target": "401"})]

    def test_a_turn_with_no_plan_returns_an_empty_trace(self, client) -> None:
        r = client.post("/api/v3/chat", headers=self.HEADERS,
                        json={"message": "hello", "plan": False, "include_tool_trace": True})
        assert r.status_code == 200, r.text
        assert r.json()["tool_trace"] == []
