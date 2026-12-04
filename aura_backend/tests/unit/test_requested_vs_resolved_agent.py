"""Telemetry records the persona that ran (``agent``) and the one asked for (``requested_agent``).

A caller who names a persona they cannot use (an Engineer request without ``engineer_agent``) or an
unknown id is answered by the orchestrator. Telemetry used to record the *requested* name in
``agent``, so a per-persona dashboard counted turns the Engineer never ran.
"""

from __future__ import annotations

import pytest

from aura_core.domain.identifiers import UserId
from aura_core.kernel import TurnRequest

ENGINEER_CAPS = ("engineer_agent",)


def _req(agent: str, caps=(), message: str = "what is 2 + 2?") -> TurnRequest:
    return TurnRequest(message=message, user_id=UserId("fallback-user"), agent=agent,
                       capabilities=caps)


def _capture(container) -> list:
    """Every telemetry record the kernel observes (the run path and the stream path both do)."""
    seen: list = []
    original = container.kernel._observe_turn

    def spy(telemetry):
        seen.append(telemetry)
        return original(telemetry)

    container.kernel._observe_turn = spy
    return seen


class TestRun:
    @pytest.mark.parametrize(("agent", "caps", "resolved"), [
        ("orchestrator", (), "orchestrator"),
        ("finance_advisor", (), "finance_advisor"),
        ("engineer", (), "orchestrator"),               # no engineer_agent: falls back
        ("engineer", ENGINEER_CAPS, "engineer"),        # entitled: runs as asked
        ("no_such_persona", (), "orchestrator"),        # unknown id: falls back
    ])
    async def test_agent_is_the_resolved_persona(self, container, agent, caps, resolved) -> None:
        await container.startup()
        if resolved == "engineer":
            from datetime import datetime, timezone

            from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION

            await container.engineer_consent.accept(
                UserId("fallback-user"), ENGINEER_CONSENT_NOTICE_VERSION,
                at=datetime(2026, 11, 30, tzinfo=timezone.utc))
        telemetry = (await container.kernel.run(_req(agent, caps))).telemetry
        assert telemetry.agent == resolved
        assert telemetry.requested_agent == agent
        assert telemetry.as_dict()["agent"] == resolved
        assert telemetry.as_dict()["requested_agent"] == agent

    async def test_an_engineer_request_that_falls_back_is_visible_as_such(self, container) -> None:
        await container.startup()
        result = await container.kernel.run(_req("engineer"))
        assert result.resolved_agent == "orchestrator"
        assert (result.telemetry.agent, result.telemetry.requested_agent) == (
            "orchestrator", "engineer")

    async def test_a_failed_turn_records_both_too(self, container) -> None:
        """The error path builds its own telemetry; it must not fall back to the requested name."""
        await container.startup()
        # Engineer entitled but no consent on record: refused before planning, as the Engineer.
        refused = await container.kernel.run(_req("engineer", ENGINEER_CAPS))
        assert refused.telemetry.error_kind == "consent_required"
        assert (refused.telemetry.agent, refused.telemetry.requested_agent) == (
            "engineer", "engineer")


class TestStream:
    async def test_the_streamed_turn_records_the_resolved_persona(self, container) -> None:
        await container.startup()
        seen = _capture(container)
        frames = [f async for f in container.kernel.stream(_req("engineer"))]
        assert frames[-1]["type"] == "done"
        assert frames[-1]["resolved_agent"] == "orchestrator"
        telemetry = seen[-1]
        assert (telemetry.agent, telemetry.requested_agent) == ("orchestrator", "engineer")

    async def test_an_honoured_request_is_recorded_once_as_itself(self, container) -> None:
        await container.startup()
        seen = _capture(container)
        _ = [f async for f in container.kernel.stream(_req("finance_advisor"))]
        assert (seen[-1].agent, seen[-1].requested_agent) == ("finance_advisor", "finance_advisor")


class TestTelemetryShape:
    def test_a_record_that_never_set_it_reads_as_the_same_agent(self) -> None:
        from aura_core.domain.identifiers import CorrelationId, TurnId
        from aura_core.domain.telemetry import TurnTelemetry

        t = TurnTelemetry(correlation_id=CorrelationId.new(), turn_id=TurnId.new(), agent="engineer")
        assert t.as_dict()["requested_agent"] == "engineer"
