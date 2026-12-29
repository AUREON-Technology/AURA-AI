"""A message sent while AURA works reaches one session's turn, is checked, and is never lost
(docs/plans/code-sessions-one-screen_plan.md, ADR-059 update 2026-12-29).

What was missing: a redirect went to every running turn of the person, nothing said which message was
taken, one that arrived during the last step was dropped, one whose new plan failed was dropped, and the
words skipped the guards that every other message goes through.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.domain.identifiers import UserId
from aura_core.execution.agentic_loop import AgenticExecutor
from aura_core.execution.engine import ExecutionOutcome
from aura_core.kernel import active_turns as at
from aura_core.kernel.active_turns import ActiveTurns
from aura_core.llm.cache import InMemoryCache
from tests.unit.test_autonomy_profile import CAPS
from tests.unit.test_pause_redirect import _Executor, _plan, _Planner, _run_ctx, ctx  # noqa: F401


class TestOneSession:
    def test_only_the_named_sessions_turn_takes_it(self) -> None:
        async def go() -> None:
            turns = ActiveTurns()
            with turns.track("u1", "t1", kind="stream", session_id="a") as a, \
                    turns.track("u1", "t2", kind="stream", session_id="b") as b:
                assert turns.redirect_user("u1", "use a cursor", session_id="a", instruction_id="i1") == 1
                assert a.redirects == ["use a cursor"] and a.redirects[0].id == "i1" and b.redirects == []
                assert turns.redirect_user("u1", "hello", session_id="nope") == 0
                assert turns.redirect_user("u1", "everyone") == 2  # without a session: as before

        asyncio.run(go())

    def test_sending_the_same_id_again_does_not_steer_twice(self) -> None:
        async def go() -> None:
            turns = ActiveTurns()
            with turns.track("u1", "t1", kind="stream", session_id="a") as entry:
                for _ in range(3):
                    assert turns.redirect_user("u1", "x", session_id="a", instruction_id="i1") == 1
                assert entry.redirects == ["x"]
                await turns.checkpoint("u1", "t1")  # taken
                turns.redirect_user("u1", "x", session_id="a", instruction_id="i1")
                assert entry.redirects == []

        asyncio.run(go())

    async def test_it_crosses_workers_and_still_reaches_only_that_session(self, monkeypatch) -> None:
        monkeypatch.setattr(at, "POLL_S", 0.02)
        cache = InMemoryCache()
        here, there = ActiveTurns(shared=cache), ActiveTurns(shared=cache)
        with there.track("u1", "t1", kind="stream", session_id="a") as a, \
                there.track("u1", "t2", kind="stream", session_id="b") as b:
            await asyncio.sleep(0.1)
            await here.signal("u1", "redirect", "use a cursor", session_id="a", instruction_id="i1")
            for _ in range(100):
                if a.redirects:
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.1)
            assert [(str(r), r.id) for r in a.redirects] == [("use a cursor", "i1")] and b.redirects == []


class _LateExecutor(_Executor):
    """The person writes while the last step runs: by then nothing is left to hold before."""

    def __init__(self, turns: ActiveTurns) -> None:
        super().__init__()
        self._turns = turns

    async def execute(self, plan, **kwargs):
        self.passes += 1
        if self.passes == 1:
            self._turns.redirect_user("u1", "and update the readme", instruction_id="late")
        steps = tuple(s.succeeded("ok", 1.0) for s in plan.steps)
        return ExecutionOutcome(plan=plan.with_steps(steps), results={}, succeeded=True)


async def _events(agentic, ctx, turns):
    out = []
    with turns.track("u1", "t1", kind="stream"):
        async for item in agentic.stream(_plan(), context=ctx, max_iterations=5, deadline_s=10.0,
                                         run_context=_run_ctx()):
            out.append(item)
    frames = [i.as_frame() for i in out if hasattr(i, "as_frame")]
    return out[-1], [f for f in frames if f["type"].startswith("redirect")]


class TestTheLoop:
    async def test_a_message_sent_during_the_last_step_is_taken(self, ctx) -> None:  # noqa: F811
        turns = ActiveTurns()
        planner, executor = _Planner(), _LateExecutor(turns)
        agentic = AgenticExecutor(planner=planner, executor=executor, turn_controls=turns)
        outcome, frames = await _events(agentic, ctx, turns)
        assert outcome.succeeded and executor.passes == 2
        assert planner.calls[0][0] == "user_redirect" and "update the readme" in planner.calls[0][1][0]
        assert [(f["type"], f["ids"], f["instructions"]) for f in frames] == [
            ("redirected", ["late"], ["and update the readme"])]
        assert outcome.loop.instructions == ["and update the readme"]

    async def test_a_new_plan_that_fails_says_so(self, ctx) -> None:  # noqa: F811
        class Failing(_Planner):
            async def replan(self, plan, **kwargs):
                from aura_core.domain.errors import PlanningError

                raise PlanningError("no")

        turns = ActiveTurns()
        agentic = AgenticExecutor(planner=Failing(), executor=_LateExecutor(turns), turn_controls=turns)
        outcome, frames = await _events(agentic, ctx, turns)
        assert [f["type"] for f in frames] == ["redirected", "redirect_failed"]
        assert frames[1]["ids"] == ["late"] and outcome.loop.instructions == []

    async def test_a_refused_message_is_never_planned_with(self, ctx) -> None:  # noqa: F811
        async def guard(text, user_id, turn_id):
            raise RuntimeError("blocked")

        turns = ActiveTurns()
        planner = _Planner()
        agentic = AgenticExecutor(planner=planner, executor=_LateExecutor(turns), turn_controls=turns)
        agentic.instruction_guard = guard
        outcome, frames = await _events(agentic, ctx, turns)
        assert planner.calls == [] and [f["type"] for f in frames] == ["redirect_failed"]
        assert frames[0]["ids"] == ["late"] and outcome.succeeded


class TestTheKernel:
    async def test_the_guards_of_an_ordinary_message_apply(self, container, monkeypatch) -> None:
        seen = []

        async def guard_input(text, *, user_id, turn_id):
            seen.append((text, user_id, turn_id.value))
            return SimpleNamespace(text="cleaned")

        monkeypatch.setattr(container.kernel._deps.safety, "guard_input", guard_input)
        assert await container.kernel._guard_instruction("raw", UserId("u1"), "t1") == "cleaned"
        assert seen == [("raw", UserId("u1"), "t1")]
        assert container.kernel._deps.agentic_executor.instruction_guard == container.kernel._guard_instruction

    def test_the_answer_and_the_history_have_what_was_added(self, container) -> None:
        outcome = SimpleNamespace(loop=SimpleNamespace(instructions=["use a cursor"]))
        added = container.kernel._with_instructions("Add pagination", outcome)
        assert added.startswith("Add pagination\n") and "use a cursor" in added
        assert container.kernel._with_instructions("Hi", SimpleNamespace(loop=None)) == "Hi"


def test_the_route_steers_one_session(container) -> None:
    async def authenticator(request):
        return Principal(user_id=UserId("alice"), role="Developer", capabilities=CAPS)

    client = TestClient(build_app(container, authenticator=authenticator))

    class _Live:
        def done(self) -> bool:
            return False

    mine, other = (at.TrackedTurn(user_id="alice", turn_id=t, kind="stream", task=_Live(), session_id=s)
                   for t, s in (("t1", "a"), ("t2", "b")))
    container.kernel.active_turns._by_user["alice"] = [mine, other]
    r = client.post("/api/v3/agents/redirect", json={"instruction": "use staging", "session_id": "a",
                                                     "instruction_id": "i-1"})
    assert r.status_code == 200 and r.json()["turns_redirected"] == 1
    assert mine.redirects == ["use staging"] and other.redirects == []
    assert client.post("/api/v3/agents/redirect", json={
        "instruction": "x", "instruction_id": "bad id"}).status_code == 422
