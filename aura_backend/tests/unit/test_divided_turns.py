"""A coding turn whose task is divided between agents, from the request to the last frame (ADR-090).

The kernel, planner, agent loop, tools, policy and router are the container's own; the models are scripted."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any

import pytest

from aura_core.domain.parts import PART_OWN_TOOLS, Alone
from aura_core.kernel.turn_scope import turn_lookup_scope
from aura_core.llm.providers.echo import ScriptedTurn
from aura_core.llm.workload import current_workload

from ._loop_harness import (
    ENGINEER, PARTS_ENV, PLAN_MARKER, PYTEST, collect_stream, frames_of, make_container, ready_engineer,
    script_every_model, tool_step, write_step,
)
from ._loop_harness import engineer_turn as _engineer_turn
from .test_repository_first import _with_repository, turn as repository_turn

DIVIDING = "You lead helper agents"
SHOW = tool_step("s3", "run_command", "Run the tests", {"command": "cat a.py b.py; " + PYTEST + " --version"}, ["s1", "s2"])


def engineer_turn(message: str = "Add a.py and b.py", **extra: Any) -> Any:
    return _engineer_turn(message, code_session=True, **extra)


def part_step(step_id: str, job: str, *files: str, difficulty: str = "simple", after: tuple[str, ...] = ()) -> dict:
    return {"id": step_id, "kind": "delegate", "description": f"Part {job}", "depends_on": list(after),
            "arguments": {"job": job, "files": list(files), "difficulty": difficulty, "why": "small"}}


@dataclass
class Models:
    """``main``: the main agent's plans, in order (the last repeats). ``parts``: job -> the helper's plan."""

    main: list[Any]
    parts: dict[str, list[dict[str, Any]]]
    main_prompts: list[str] = field(default_factory=list)
    part_prompts: list[tuple[tuple[str, ...], str]] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)

    def turn(self, request: Any) -> ScriptedTurn:
        prompt, assigned = request.conversation.last_user_message.content, current_workload().assigned
        if assigned:
            self.part_prompts.append((assigned, prompt))
            if PLAN_MARKER not in prompt:
                return ScriptedTurn(text=f"Report from {assigned[0]}: done, VALUE is the name to use.")
            steps = next(s for job, s in self.parts.items() if f"Your part:\n{job}" in prompt)
            return ScriptedTurn(text=json.dumps({"steps": steps}))
        if PLAN_MARKER in prompt:
            self.main_prompts.append(prompt)
            plan = self.main[min(len(self.main_prompts), len(self.main)) - 1]
            return ScriptedTurn(text=json.dumps(plan if isinstance(plan, dict) else {"steps": plan}))
        self.answers.append("\n".join(str(m.content) for m in request.conversation.messages))
        return ScriptedTurn(text="All joined.")


TWO = [part_step("s1", "job-a", "a.py"), part_step("s2", "job-b", "b.py", difficulty="medium"), SHOW]
PARTS = {"job-a": [write_step("s1", "a.py", "A = 1\n")], "job-b": [write_step("s1", "b.py", "B = 2\n")]}


@pytest.fixture
def divided(monkeypatch: pytest.MonkeyPatch):
    made: list[Any] = []

    async def start(models: Models, **env: str) -> Any:
        container = make_container(monkeypatch, **{**PARTS_ENV, **env})
        made.append(container)
        await ready_engineer(container)
        script_every_model(container, models.turn)
        return container

    return start


def last_of(frames: list[Any], step_id: str) -> dict[str, Any]:
    return [f for f in frames_of(frames, "step") if f["step_id"] == step_id][-1]


async def test_two_parts_are_done_by_two_models_and_joined_by_the_main_agent(divided: Any) -> None:
    models = Models([TWO], PARTS)
    container = await divided(models)
    frames = await collect_stream(container, engineer_turn("Add a.py and b.py"))
    done = frames_of(frames, "done")[0]
    assert done["stopped_early"] is None and [s["status"] for s in done["plan_summary"]] == ["succeeded"] * 3
    assert done["parts"]["done"] == 2 and done["parts"]["limit_reached"] is False
    a, b = last_of(frames, "s1")["part"], last_of(frames, "s2")["part"]
    assert (a["model"], b["model"]) == ("Small", "Mid")
    assert a["changed"] == [{"path": "a.py", "added": 1, "removed": 0}]
    assert a["did"] == ["Write a.py"] and a["waiting"] == []
    # The main agent ran its command after both parts, and read their reports, not their work.
    assert "A = 1" in json.dumps(last_of(frames, "s3"))
    assert len(models.main_prompts) == 1 and DIVIDING in models.main_prompts[0]
    assert "Report from small" in models.answers[-1] and "Report from mid" in models.answers[-1]
    assert "".join(f["text"] for f in frames_of(frames, "token")).strip() == "All joined."


async def test_the_same_turn_without_streaming(divided: Any) -> None:
    models = Models([TWO], PARTS)
    container = await divided(models)
    result = await container.kernel.run(engineer_turn("Add a.py and b.py"))
    assert result.text == "All joined." and len(models.part_prompts) == 4


async def test_nobody_elses_turn_changes(divided: Any) -> None:
    models = Models([[write_step("s1", "a.py", "A = 1\n")]], {})
    container = await divided(models, PARALLEL_AGENTS_TEST_ACCOUNTS="someone-else")
    frames = await collect_stream(container, engineer_turn("Add a.py"))
    assert models.main_prompts and all(DIVIDING not in p for p in models.main_prompts)
    assert frames_of(frames, "done")[0]["parts"] is None
    for name in PART_OWN_TOOLS:
        assert f"- {name}" not in models.main_prompts[0]


@pytest.mark.parametrize("change", [
    {"code_session": False}, {"unattended": True}, {"pinned_model": "big"}, {"require_local": True}, {"delegation_depth": 1},
    {"agent": "orchestrator"},
])
async def test_turns_that_are_never_divided(divided: Any, change: dict[str, Any]) -> None:
    container = await divided(Models([TWO], PARTS))
    kernel, turn = container.kernel, engineer_turn()
    tools = await kernel._tool_declarations(turn)
    assert await kernel._may_divide(turn, tools)
    assert not await kernel._may_divide(replace(turn, **change), tools)
    assert not await kernel._may_divide(turn, [t for t in tools if "write" not in t["name"] and "edit" not in t["name"]])


async def test_not_on_the_persons_own_computer(divided: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    container = await divided(Models([TWO], PARTS))

    async def yes(_context: Any) -> bool:
        return True

    monkeypatch.setattr(container.tools, "runs_on_user_machine", yes)
    turn = engineer_turn()
    assert not await container.kernel._may_divide(turn, await container.kernel._tool_declarations(turn))


async def test_the_main_agent_is_not_offered_the_helpers_own_tools(divided: Any) -> None:
    container = await divided(Models([TWO], PARTS))
    turn = engineer_turn()
    offered = {t["name"] for t in await container.kernel._tool_declarations(turn)}
    assert not offered & PART_OWN_TOOLS
    assert PART_OWN_TOOLS <= {t["name"] for t in await container.kernel._part_tools(turn)}


async def test_one_part_is_only_overhead_so_the_main_agent_does_it(divided: Any) -> None:
    models = Models([[part_step("s1", "job-a", "a.py")], [write_step("s1", "a.py", "A = 1\n")]], PARTS)
    container = await divided(models)
    frames = await collect_stream(container, engineer_turn("Add a.py"))
    assert not models.part_prompts and frames_of(frames, "done")[0]["parts"] is None
    assert DIVIDING in models.main_prompts[0] and DIVIDING not in models.main_prompts[1]


async def test_a_part_that_fails_twice_is_done_by_the_main_agent(divided: Any) -> None:
    models = Models(
        [TWO, [write_step("s1", "a.py", "A = 3\n"), tool_step("s2", "run_command", "Run", {"command": "cat a.py b.py; " + PYTEST + " --version"}, ["s1"])]],
        {**PARTS, "job-a": [write_step("s1", "not-mine.py", "x\n")]},
    )
    container = await divided(models)
    frames = await collect_stream(container, engineer_turn("Add a.py and b.py"))
    done = frames_of(frames, "done")[0]
    assert done["parts"]["failed"] == 1 and done["parts"]["done"] == 1
    replanned = models.main_prompts[1]
    assert "not finished" in replanned and DIVIDING not in replanned
    assert done["stopped_early"] is None
    shown = json.dumps([f for f in frames_of(frames, "step") if f.get("tool") == "run_command"][-1])
    assert "A = 3" in shown and "B = 2" in shown


async def test_the_limit_ends_the_turn_with_what_is_ready_and_a_word_for_it(divided: Any) -> None:
    models = Models([TWO], PARTS)
    container = await divided(models, PARALLEL_AGENTS_TASK_LIMIT_USD="0.05",
                              PROVIDER_SMALL_COST_INPUT="1", PROVIDER_SMALL_COST_OUTPUT="1")
    frames = await collect_stream(container, engineer_turn("Add a.py and b.py"))
    done = frames_of(frames, "done")[0]
    assert done["stopped_early"] == "task_limit"
    assert done["parts"]["limit_reached"] is True and done["parts"]["limit_percent"] == 100
    assert not [f for f in frames_of(frames, "step") if f.get("tool") == "run_command"]


#: What the main agent's own model costs in the tests of a task's limit: any one call is over 0.05.
PRICED = {f"PROVIDER_{n}_COST_{k}": "0.03" for n in ("ECHO", "BIG") for k in ("INPUT", "OUTPUT")}
ALONE = [
    {"id": "s1", "kind": "generate", "description": "Write a.py", "depends_on": [],
     "arguments": {"path": "a.py", "instructions": "A = 1"}},
    tool_step("s2", "write_file", "Save a.py", {"path": "a.py", "content": "${s1.output}"}, ["s1"]),
    # Without a check at the end the loop plans again before the first step, which costs too.
    tool_step("s3", "run_command", "Run", {"command": PYTEST + " --version"}, ["s2"]),
]


async def test_a_task_one_agent_does_alone_has_the_same_limit(divided: Any) -> None:
    container = await divided(Models([ALONE], {}), PARALLEL_AGENTS_TASK_LIMIT_USD="0.05", **PRICED)
    done = frames_of(await collect_stream(container, engineer_turn("Add a.py")), "done")[0]
    assert done["stopped_early"] == "task_limit" and done["parts"] is None


async def test_nobody_elses_task_has_a_limit(divided: Any) -> None:
    container = await divided(Models([ALONE], {}), PARALLEL_AGENTS_TASK_LIMIT_USD="0.05",
                              PARALLEL_AGENTS_TEST_ACCOUNTS="someone-else", **PRICED)
    done = frames_of(await collect_stream(container, engineer_turn("Add a.py")), "done")[0]
    assert done["stopped_early"] is None


@pytest.mark.parametrize(("limit", "ended"), [("0.05", "task_limit"), ("20", None)])
async def test_an_ok_does_not_start_the_limit_again(divided: Any, limit: str, ended: str | None) -> None:
    container = await divided(Models([ALONE], {}), PARALLEL_AGENTS_TASK_LIMIT_USD=limit, **PRICED)
    turn = engineer_turn("Add a.py", plan_mode="review")
    held = frames_of(await collect_stream(container, turn), "done")[0]["pending_tool_calls"]
    # The resumed turn makes no plan, so nothing of its own has been spent when the file is to be written.
    frames = await collect_stream(container, replace(
        turn, message="go", plan_mode=None, approval_ids=tuple(c["approval_id"] for c in held)))
    assert last_of(frames, "s1")["status"] == ("blocked" if ended else "succeeded")
    assert frames_of(frames, "done")[0]["stopped_early"] == ended


async def test_a_call_the_person_approved_runs_even_at_the_limit(divided: Any) -> None:
    models = Models([[
        write_step("s1", "a.py", "A = 1\n"), ALONE[0] | {"id": "s2", "depends_on": ["s1"]},
        ALONE[2] | {"id": "s3", "depends_on": ["s2"]}]], {})
    container = await divided(models, PARALLEL_AGENTS_TASK_LIMIT_USD="0.05", **PRICED)
    turn = engineer_turn("Add a.py", plan_mode="review")
    held = frames_of(await collect_stream(container, turn), "done")[0]["pending_tool_calls"]
    frames = await collect_stream(container, replace(
        turn, message="go", plan_mode=None, approval_ids=tuple(c["approval_id"] for c in held)))
    assert last_of(frames, "s1")["status"] == "succeeded"
    assert last_of(frames, "s2")["status"] == "blocked"
    assert frames_of(frames, "done")[0]["stopped_early"] == "task_limit"


async def test_plan_mode_shows_the_parts_and_waits(divided: Any) -> None:
    models = Models([TWO], PARTS)
    container = await divided(models)
    turn = engineer_turn("Add a.py and b.py", plan_mode="review")
    held = frames_of(await collect_stream(container, turn), "done")[0]
    assert not models.part_prompts
    calls = held["pending_tool_calls"]
    assert [c["tool"] for c in calls] == ["delegate", "delegate", "run_command"]
    assert calls[0]["headline"] == "Another agent: job-a" and "permission_lock" not in calls[0]
    frames = await collect_stream(container, replace(
        turn, message="go", plan_mode=None, approval_ids=tuple(c["approval_id"] for c in calls)))
    done = frames_of(frames, "done")[0]
    assert done["parts"]["done"] == 2 and last_of(frames, "s1")["part"]["model"] == "Small"


async def test_a_repository_is_looked_at_first_and_then_divided_by_its_real_folders(divided: Any) -> None:
    refund, ship = "shop-backend/src/Modules/Payments/Refund.cs", "shop-backend/src/Modules/Shipping/Label.cs"
    models = Models(
        [[part_step("s1", "job-a", refund), part_step("s2", "job-b", ship),
          tool_step("s3", "run_command", "Run", {"command": f"cat {refund} {ship}; {PYTEST} --version"}, ["s1", "s2"])]],
        {"job-a": [write_step("s1", refund, "class Refund;\n")], "job-b": [write_step("s1", ship, "class Label;\n")]})
    container = await divided(models)
    _with_repository(container)
    frames = await collect_stream(container, repository_turn("Add refunds and shipping labels. Use several agents."))
    done = frames_of(frames, "done")[0]
    assert done["parts"]["done"] == 2 and done["stopped_early"] is None
    prompt = models.main_prompts[0]
    assert DIVIDING in prompt and "shop-backend/src/Modules/Shipping/ (" in prompt and len(models.main_prompts) == 1
    # A helper gets the folders too: it has not seen the conversation the look belongs to.
    assert all("src/Modules/Shipping" in p for _, p in models.part_prompts if PLAN_MARKER in p)
    shown = json.dumps(last_of(frames, "s3"))
    assert "class Refund" in shown and "class Label" in shown


def said(frames: list[Any]) -> str:
    return "".join(f["text"] for f in frames_of(frames, "token")).strip()


KEPT = {"steps": [write_step("s1", "a.py", "A = 1\n"), ALONE[2] | {"id": "s2", "depends_on": ["s1"]}], "alone": "small"}


async def test_the_answer_says_why_one_agent_did_it(divided: Any) -> None:
    container = await divided(Models([KEPT], {}))
    frames = await collect_stream(container, engineer_turn("Add a.py"))
    assert said(frames) == "All joined.\n\nOne agent did this, because it is a small change."
    assert (await container.kernel.run(engineer_turn("Add a.py"))).text == said(frames)
    arabic = await collect_stream(container, engineer_turn("ضيف ملف a.py للمشروع"))
    assert said(arabic).endswith(Alone.SMALL.line("ar")) and Alone.SMALL.line("ar") != Alone.SMALL.line("en")


async def test_the_reason_is_said_once_at_the_end_not_with_every_ok(divided: Any) -> None:
    container = await divided(Models([KEPT], {}))
    turn = engineer_turn("Add a.py", plan_mode="review")
    first = await collect_stream(container, turn)
    assert "One agent" not in said(first)
    frames = await collect_stream(container, replace(turn, message="go", plan_mode=None, approval_ids=tuple(
        c["approval_id"] for c in frames_of(first, "done")[0]["pending_tool_calls"])))
    assert said(frames).endswith(Alone.SMALL.line("en"))


@pytest.mark.parametrize(("plan", "env"), [
    (TWO, {}),                                                             # helpers did it
    ([ALONE[2] | {"id": "s1", "depends_on": []}], {}),                     # nothing was changed
    (KEPT, {"PARALLEL_AGENTS_TEST_ACCOUNTS": "someone-else"}),             # helpers are not on offer
    (ALONE, {"PARALLEL_AGENTS_TASK_LIMIT_USD": "0.05", **PRICED}),         # not finished
])
async def test_when_no_reason_is_given(divided: Any, plan: Any, env: dict[str, str]) -> None:
    container = await divided(Models([plan], PARTS), **env)
    assert "One agent" not in said(await collect_stream(container, engineer_turn("Add a.py and b.py")))


async def test_a_part_that_waits_for_a_free_agent_is_shown_from_the_start(divided: Any) -> None:
    jobs = "abcd"
    models = Models(
        [[part_step(f"s{i}", f"job-{j}", f"{j}.py") for i, j in enumerate(jobs, 1)] + [
            tool_step("s5", "run_command", "Run", {"command": PYTEST + " --version"}, ["s1"])]],
        {f"job-{j}": [write_step("s1", f"{j}.py", "X = 1\n")] for j in jobs})
    container = await divided(models)
    frames = await collect_stream(container, engineer_turn())
    parts = [f["part"] for f in frames_of(frames, "step") if f.get("part")]
    assert parts[0]["waiting"] == [{"step_id": "s4", "title": "Part job-d"}] and parts[-1]["waiting"] == []
    assert frames_of(frames, "done")[0]["parts"]["done"] == 4


async def test_an_answer_may_say_what_helpers_wrote(divided: Any) -> None:
    container = await divided(Models([TWO], PARTS))
    claim = ("I've created a.py for you.", (), (), ())
    with turn_lookup_scope() as lookups:
        assert container.kernel._is_unbacked_claim(*claim)
        lookups.parts = SimpleNamespace(wrote=False)
        assert container.kernel._is_unbacked_claim(*claim)
        lookups.parts.wrote = True
        assert not container.kernel._is_unbacked_claim(*claim)
