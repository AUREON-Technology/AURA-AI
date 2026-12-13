"""A message sent from the phone and relayed by the desktop IDE runs under the phone's rules.

The IDE polls the phone's Remote Control commands and sends each message as a chat turn with its own
desktop token. Before this change that turn read as typed at the desk: the server held none of its
side effects, the daemon ran it as a desktop task, and the computer's "allow control from my phone
and the web" switch was never consulted. These tests pin the fix, end to end on the in-memory stack:

* the server refuses a phone *message* unless that computer's Remote Control switch is on (fail
  closed: off, unreadable and no daemon all refuse); a *stop* is always allowed;
* a chat turn that names the link it relays (``remote_link_id``) gets the remote origin, so the
  existing remote policy hold, the daemon's switches and its approvals all apply; the link must be
  the caller's own;
* a held call keeps its remote origin when it is approved at the desk.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import PlanId, StepId, UserId  # noqa: E402
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind  # noqa: E402
from aura_core.execution.confirmations import PendingCall, PendingConfirmationStore  # noqa: E402
from aura_core.kernel.kernel import AIKernel, TurnRequest  # noqa: E402
from aura_core.llm.cache import InMemoryCache  # noqa: E402
from tests.unit.test_autonomy_profile import CAPS  # noqa: E402

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
DESK = {"Authorization": "Bearer alice-desk"}
PHONE = {"Authorization": "Bearer alice-phone"}
BOB = {"Authorization": "Bearer bob-desk"}


class _Daemon:
    def __init__(self, remote_control: Any) -> None:
        self.remote_control = remote_control

    async def call(self, method, params, *, timeout_s):
        if self.remote_control == "broken":
            raise RuntimeError("went away")
        return {"roots": [], "remote_control": self.remote_control}


class _Registry:
    def __init__(self) -> None:
        self.connected: dict = {}

    async def resolve(self, user_id, device_id=None):
        if device_id is None:
            return next(iter(self.connected.values()), None)
        return self.connected.get(device_id)


@pytest.fixture
def env(container):
    container.clock = FrozenClock(T0)
    container.host_agent_registry = _Registry()
    seen: list[Any] = []

    async def capture(request):
        seen.append(request)
        raise RuntimeError("stop here")

    container.kernel.run = capture  # type: ignore[method-assign]

    async def authenticator(request):
        token = request.headers.get("authorization", "")[7:]
        users = {
            "alice-desk": ("alice", "desktop"), "alice-phone": ("alice", None), "bob-desk": ("bob", "desktop"),
        }
        if token not in users:
            raise AuthenticationError("unknown principal")
        user, platform = users[token]
        return Principal(user_id=UserId(user), role="Developer", capabilities=CAPS, client_platform=platform)

    client = TestClient(build_app(container, authenticator=authenticator), raise_server_exceptions=False)
    return client, container, seen


def _pair(client) -> str:
    key = client.post("/api/v3/remote/pair/keys", headers=PHONE, json={"phone_name": "Pixel"}).json()
    r = client.post("/api/v3/remote/pair/accept", headers=DESK,
                    json={"key": key["key"], "device_name": "ANAS-PC", "platform": "windows"})
    assert r.status_code == 200, r.text
    link = r.json()["link_id"]
    r = client.put(f"/api/v3/remote/links/{link}/sessions/s1", headers=DESK, json={"project_id": "p1", "title": "Fix login"})
    assert r.status_code == 200, r.text
    return link


def _send(client, kind="message", text="add tests"):
    return client.post("/api/v3/remote/sessions/s1/commands", headers=PHONE, json={"kind": kind, "text": text})


class TestThePhoneMessageNeedsTheComputersSwitch:
    def test_a_message_is_refused_while_remote_control_is_off(self, env) -> None:
        client, container, _ = env
        _pair(client)
        container.host_agent_registry.connected = {None: _Daemon(False)}
        r = _send(client)
        assert r.status_code == 409 and r.json()["error"] == "remote_control_disabled"

    def test_a_switch_that_cannot_be_read_refuses_it(self, env) -> None:
        client, container, _ = env
        _pair(client)
        for unknown in ("broken", None, "yes"):
            container.host_agent_registry.connected = {None: _Daemon(unknown)}
            r = _send(client)
            assert r.status_code == 409 and r.json()["error"] == "remote_control_disabled", unknown

    def test_no_daemon_refuses_it_even_while_the_ide_is_online(self, env) -> None:
        client, _, _ = env
        _pair(client)  # the IDE's own writes keep the desktop online, with no daemon connected
        r = _send(client)
        assert r.status_code == 409 and r.json()["error"] == "remote_control_disabled"

    def test_a_message_is_queued_when_remote_control_is_on(self, env) -> None:
        client, container, _ = env
        link = _pair(client)
        container.host_agent_registry.connected = {None: _Daemon(True)}
        assert _send(client).status_code == 201
        got = client.get(f"/api/v3/remote/links/{link}/sessions/s1/commands", headers=DESK).json()["commands"]
        assert [(c["kind"], c["text"]) for c in got] == [("message", "add tests")]

    def test_stop_is_always_allowed(self, env) -> None:
        client, container, _ = env
        _pair(client)
        container.host_agent_registry.connected = {None: _Daemon(False)}
        assert _send(client, kind="stop", text="").status_code == 201


class TestTheRelayedTurnIsRemote:
    def test_naming_the_link_makes_a_desktop_turn_remote(self, env) -> None:
        client, _, seen = env
        link = _pair(client)
        client.post("/api/v3/chat", headers=DESK, json={"message": "add tests", "remote_link_id": link})
        assert seen and seen[-1].origin == "remote"

    def test_without_it_the_desk_s_own_turn_is_unchanged(self, env) -> None:
        client, _, seen = env
        _pair(client)
        client.post("/api/v3/chat", headers=DESK, json={"message": "add tests"})
        assert seen and seen[-1].origin == "desktop"

    def test_an_unknown_or_someone_elses_link_is_refused(self, env) -> None:
        client, _, seen = env
        link = _pair(client)
        assert client.post("/api/v3/chat", headers=DESK,
                           json={"message": "x", "remote_link_id": "nope"}).status_code == 404
        assert client.post("/api/v3/chat", headers=BOB,
                           json={"message": "x", "remote_link_id": link}).status_code == 404
        assert client.post("/api/v3/chat", headers=DESK,
                           json={"message": "x", "remote_link_id": "bad id"}).status_code == 422
        assert seen == []


def _plan() -> Plan:
    step = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, description="run", tool="run_command",
                    arguments={"command": "rm -rf build"})
    return Plan(id=PlanId.new(), goal=Goal(description="clean"), steps=(step,))


class TestAHeldPhoneCallStaysRemote:
    async def _held(self, origin: str | None):
        store = PendingConfirmationStore(InMemoryCache())
        ids = await store.issue(
            user_id="alice", session_id="s-1", agent="engineer", message="clean", plan=_plan(),
            tainted=False, calls=[PendingCall("s1", "step_s1", "run_command", {"command": "rm -rf build"})],
            origin=origin,
        )
        return store, ids["step_s1"]

    async def test_the_store_keeps_the_origin(self) -> None:
        store, approval = await self._held("remote")
        assert (await store.peek([approval], user_id="alice", session_id="s-1")).origin == "remote"
        assert (await store.claim([approval], user_id="alice", session_id="s-1")).origin == "remote"

    async def test_approving_it_at_the_desk_still_resumes_it_as_remote(self) -> None:
        store, approval = await self._held("remote")
        resume = await store.claim([approval], user_id="alice", session_id="s-1")
        desk = TurnRequest(message="", user_id=UserId("alice"), origin="desktop")
        assert AIKernel._resumed_request(desk, resume).origin == "remote"

    async def test_a_desk_call_approved_at_the_desk_stays_desktop(self) -> None:
        store, approval = await self._held("desktop")
        resume = await store.claim([approval], user_id="alice", session_id="s-1")
        desk = TurnRequest(message="", user_id=UserId("alice"), origin="desktop")
        assert AIKernel._resumed_request(desk, resume).origin == "desktop"

    async def test_a_desk_call_approved_from_the_phone_is_remote(self) -> None:
        store, approval = await self._held("desktop")
        resume = await store.claim([approval], user_id="alice", session_id="s-1")
        phone = TurnRequest(message="", user_id=UserId("alice"), origin="remote")
        assert AIKernel._resumed_request(phone, resume).origin == "remote"
