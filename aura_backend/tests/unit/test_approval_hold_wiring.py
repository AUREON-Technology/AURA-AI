"""Approval hold (ADR-072 WP-06): settings, what the container wires, the turn-end hand-off and
Stop while waiting over HTTP. Everything ships off: with the flag unset nothing here exists."""

from __future__ import annotations

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.config.settings import ApprovalHoldSettings, load_settings
from aura_core.container import Container
from aura_core.domain.errors import AuthenticationError, ConfigurationError
from aura_core.domain.events import TurnCompleted
from aura_core.domain.identifiers import CorrelationId, TurnId, UserId

from .test_approval_hold import DAY
from .test_cloud_sandbox_wiring import _cloud, configure  # noqa: F401 (fixture)
from .test_turn_runs_api import _auth, _body, _drive, _until_done
from tests.unit.test_autonomy_profile import CAPS


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in ("AURA_APPROVAL_HOLD_ENABLED", "AURA_APPROVAL_HOLD_ENGINEER_TTL_S",
                 "AURA_APPROVAL_HOLD_RELEASE_ATTEMPTS", "AURA_SERVER_RUN_TURNS_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    yield
    monkeypatch.undo()  # before the reload, so a test's bad value is not what the next one loads
    load_settings(refresh=True, validate=False)


class TestSettings:
    def test_everything_is_off_and_the_window_is_a_day_by_default(self) -> None:
        settings = load_settings(refresh=True, validate=False).approval_hold

        assert settings == ApprovalHoldSettings()
        assert settings.enabled is False and settings.engineer_ttl_s == DAY

    def test_the_flag_and_the_window_come_from_the_environment(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_APPROVAL_HOLD_ENABLED", "true")
        monkeypatch.setenv("AURA_APPROVAL_HOLD_ENGINEER_TTL_S", "7200")

        settings = load_settings(refresh=True, validate=False).approval_hold

        assert settings.enabled is True and settings.engineer_ttl_s == 7200

    @pytest.mark.parametrize("value", ["60", "99999999", "soon"])
    def test_a_window_outside_one_hour_to_a_week_is_refused(self, monkeypatch, value) -> None:
        monkeypatch.setenv("AURA_APPROVAL_HOLD_ENGINEER_TTL_S", value)
        with pytest.raises(ConfigurationError, match="AURA_APPROVAL_HOLD_ENGINEER_TTL_S"):
            load_settings(refresh=True, validate=False)


class TestWhatTheContainerWires:
    def test_off_by_default(self) -> None:
        container = Container(load_settings(refresh=True, validate=False))

        assert container.approval_holds is None and container.kernel._deps.approval_holds is None

    def test_the_flag_without_a_cloud_sandbox_wires_nothing(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_APPROVAL_HOLD_ENABLED", "true")

        container = Container(load_settings(refresh=True, validate=False))

        assert container.approval_holds is None  # no per-person cloud manager to save and restore

    def test_the_flag_with_a_cloud_sandbox_wires_the_coordinator_into_the_kernel(
        self, configure, monkeypatch  # noqa: F811
    ) -> None:
        container = Container(_cloud(configure, APPROVAL_HOLD_ENABLED="true"))

        assert container.approval_holds is not None
        assert container.kernel._deps.approval_holds is container.approval_holds
        assert container.approval_holds.ttl_for_engineer() == DAY

    def test_a_cloud_sandbox_without_the_flag_keeps_the_plain_save(self, configure) -> None:  # noqa: F811
        container = Container(_cloud(configure))

        assert container.approval_holds is None


class TestTheTurnEndHandOff:
    async def test_a_turn_that_held_a_call_is_released_by_the_coordinator_not_the_plain_save(
        self, configure, monkeypatch  # noqa: F811
    ) -> None:
        container = Container(_cloud(configure, APPROVAL_HOLD_ENABLED="true"))
        holds, manager = container.approval_holds, container.workspace_manager
        plain_saves: list[str] = []
        monkeypatch.setattr(manager, "finish_turn_in_background", plain_saves.append)
        manager.note_turn("c-held", UserId("ana"), "ana/app")
        await holds.note_hold(
            approval_ids=["apr.tok1.n1"], user_id="ana", session_id="s", correlation_id="c-held",
            ttl_s=DAY)
        manager.note_turn("c-plain", UserId("ana"), "ana/app")

        for correlation in ("c-held", "c-plain"):
            await container.events.publish(TurnCompleted(
                correlation_id=CorrelationId(correlation), turn_id=TurnId.new(), outcome="success",
                provider="echo", model="echo", total_tokens=1, cost_usd=0.0, duration_ms=1.0,
                degraded=False))
        await asyncio.gather(*holds._background)

        assert plain_saves == ["c-plain"]
        assert (await holds._registry.get("tok1")).state in ("saved", "save_failed")


def _app(container) -> TestClient:
    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if header != "Bearer alice":
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId("alice"), role="Developer", capabilities=CAPS)

    return TestClient(build_app(container, authenticator=authenticator))


class _Pauses:
    """A scripted ``kernel.stream`` that ends holding a call for approval."""

    def __init__(self) -> None:
        self.gate = threading.Event()

    async def __call__(self, turn):
        yield {"type": "token", "text": "I need your approval."}
        while not self.gate.is_set():
            await asyncio.sleep(0.01)
        yield {"type": "done", "answer": "waiting", "needs_confirmation": True}


class TestStopWhileWaiting:
    def test_stop_ends_the_hold_and_is_idempotent(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
        container = Container(load_settings(refresh=True, validate=False))
        cancelled: list[tuple] = []

        class Holds:
            async def cancel(self, owner, session):
                cancelled.append((owner, session))
                return len(cancelled) == 1

        container.approval_holds = Holds()
        script = _Pauses()
        monkeypatch.setattr(container.kernel, "stream", script)
        with _app(container) as client:
            out, _ = _drive(client, _auth("alice"), _body("s-wait"))
            run_id = out["headers"]["x-run-id"]
            script.gate.set()
            _, status = _until_done(client, run_id, "alice")
            assert status == "waiting_approval"

            first = client.post(f"/api/v3/chat/runs/{run_id}/stop", headers=_auth("alice")).json()
            second = client.post(f"/api/v3/chat/runs/{run_id}/stop", headers=_auth("alice")).json()

        assert first == {"stopped": True, "status": "waiting_approval", "hold_cancelled": True}
        assert second == {"stopped": False, "status": "waiting_approval"}
        assert cancelled == [("alice", "s-wait"), ("alice", "s-wait")]

    def test_without_the_coordinator_stop_answers_as_before(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SERVER_RUN_TURNS_ENABLED", "true")
        container = Container(load_settings(refresh=True, validate=False))
        script = _Pauses()
        monkeypatch.setattr(container.kernel, "stream", script)
        with _app(container) as client:
            out, _ = _drive(client, _auth("alice"), _body("s-wait"))
            run_id = out["headers"]["x-run-id"]
            script.gate.set()
            _until_done(client, run_id, "alice")

            stopped = client.post(f"/api/v3/chat/runs/{run_id}/stop", headers=_auth("alice")).json()

        assert stopped == {"stopped": False, "status": "waiting_approval"}
