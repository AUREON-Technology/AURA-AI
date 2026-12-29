"""What the parts of a divided coding task mean before anything runs (ADR-090)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from aura_core.domain.errors import PlanningError
from aura_core.domain.identifiers import StepId
from aura_core.domain.parts import (
    MAX_PARTS, Difficulty, PartModels, PartSpec, arrange, can_overlap, clean_path, may_write, written_paths,
)


@dataclass(frozen=True)
class Step:
    id: StepId
    kind: str
    depends_on: tuple[StepId, ...] = ()
    arguments: dict[str, Any] = field(default_factory=dict)


def part(n: int, *files: str, after: tuple[int, ...] = ()) -> Step:
    return Step(StepId(f"s{n}"), "delegate", tuple(StepId(f"s{d}") for d in after),
                {"job": f"job {n}", "files": list(files)})


def tool(n: int, after: tuple[int, ...] = ()) -> Step:
    return Step(StepId(f"s{n}"), "tool", tuple(StepId(f"s{d}") for d in after))


def waits(steps: list[Step]) -> dict[str, set[str]]:
    return {s.id.value: {d.value for d in s.depends_on} for s in steps}


class TestPaths:
    @pytest.mark.parametrize("given, path", [
        ("api/export.py", "api/export.py"), ("./api//export.py", "api/export.py"),
        ("api\\export.py", "api/export.py"), (" a.txt ", "a.txt"), ("app/[id]/x.py", "app/[id]/x.py"),
        ("/etc/passwd", None), ("../x", None), ("a/../../x", None), ("C:/x", None), ("~/x", None),
        ("src/", None), ("src/*.py", None), ("", None), (None, None), ("a\nb", None), (".", None),
    ])
    def test_one_spelling_or_none(self, given: Any, path: str | None) -> None:
        assert clean_path(given) == path


class TestPartSpec:
    def test_reads_a_part(self) -> None:
        spec = PartSpec.of({"job": " Add it ", "files": ["a.py", "./A.py", "b.py"], "difficulty": "Simple",
                            "why": "small\n edit"})
        assert spec == PartSpec("Add it", ("a.py", "b.py"), Difficulty.SIMPLE, "small edit")

    def test_a_part_without_files_only_reads(self) -> None:
        assert PartSpec.of({"job": "Find the old report code"}).files == ()

    def test_an_unknown_rating_is_medium(self) -> None:
        assert PartSpec.of({"job": "x", "difficulty": "trivial!!"}).difficulty is Difficulty.MEDIUM

    @pytest.mark.parametrize("arguments", [
        None, {}, {"job": " "}, {"job": "x", "files": ["../../.ssh/config"]}, {"job": "x", "files": "src/*"},
        {"job": "x", "files": [f"f{i}.py" for i in range(25)]}, {"job": "x", "files": [3]},
    ])
    def test_a_part_nobody_could_work_on_is_refused(self, arguments: Any) -> None:
        with pytest.raises(PlanningError):
            PartSpec.of(arguments)


class TestOwnership:
    def test_inside_its_files(self) -> None:
        assert may_write(["a.py"], "write_file", {"path": "./a.py", "content": ""})
        assert may_write(["a.py"], "edit_file", {"path": "A.py"})
        assert may_write(["a.py", "b.py"], "write_files", {"operations": [{"path": "a.py"}, {"path": "b.py"}]})

    def test_anything_else_is_a_no(self) -> None:
        assert not may_write(["a.py"], "write_file", {"path": "b.py"})
        assert not may_write(["a.py"], "write_files", {"operations": [{"path": "a.py"}, {"path": "b.py"}]})
        assert not may_write(["a.py"], "write_files", {"operations": []})
        assert not may_write(["a.py"], "write_files", {"operations": [{"path": "a.py"}, "b.py"]})
        assert not may_write(["a.py"], "write_file", {"path": "x/../a.py"})
        assert not may_write(["a.py"], "delete_file", {"path": "a.py"})
        assert not may_write(["a.py"], "run_command", {"command": "rm a.py"})
        assert not may_write([], "write_file", {"path": "a.py"})

    def test_what_a_command_writes_cannot_be_told(self) -> None:
        assert written_paths("run_command", {"command": "x"}) is None


class TestArrange:
    def test_parts_with_their_own_files_run_together_and_the_rest_waits(self) -> None:
        got = arrange([part(1, "a.py"), part(2, "b.py"), tool(3)])
        assert waits(got) == {"s1": set(), "s2": set(), "s3": {"s1", "s2"}}
        assert can_overlap(got)

    def test_parts_wait_for_what_the_main_agent_wrote_first(self) -> None:
        assert waits(arrange([tool(1), part(2, "a.py"), part(3, "b.py")])) == {
            "s1": set(), "s2": {"s1"}, "s3": {"s1"}}

    def test_two_parts_with_one_file_run_one_after_the_other(self) -> None:
        got = arrange([part(1, "a.py", "Shared.py"), part(2, "shared.py"), part(3, "c.py")])
        assert waits(got) == {"s1": set(), "s2": {"s1"}, "s3": set()}
        assert can_overlap(got)

    def test_a_forward_reference_is_put_in_order_not_into_a_circle(self) -> None:
        got = arrange([tool(1, after=(2,)), part(2, "a.py"), part(3, "b.py")])
        assert [s.id.value for s in got] == ["s2", "s1", "s3"]
        assert waits(got)["s1"] == {"s2"}

    def test_a_chain_or_a_lone_part_cannot_overlap(self) -> None:
        assert not can_overlap(arrange([part(1, "a.py"), part(2, "b.py", after=(1,))]))
        assert not can_overlap(arrange([part(1, "a.py"), tool(2)]))
        assert not can_overlap(arrange([part(1, "a.py"), tool(2), part(3, "b.py")]))

    def test_a_plan_without_parts_is_left_exactly_as_it_was(self) -> None:
        steps = [tool(1), tool(2), tool(3, after=(1,))]
        assert arrange(steps) == steps

    def test_too_many_parts_are_refused(self) -> None:
        with pytest.raises(PlanningError):
            arrange([part(n, f"f{n}.py") for n in range(1, MAX_PARTS + 2)])


class TestPartModels:
    table = PartModels({Difficulty.SIMPLE: ("small", "open"), Difficulty.MEDIUM: ("mid",), Difficulty.HARD: ()})

    def test_the_table_decides(self) -> None:
        assert self.table.names(Difficulty.SIMPLE) == ("small", "open")

    def test_a_missing_line_goes_to_the_next_harder_then_back(self) -> None:
        assert self.table.names(Difficulty.READING) == ("mid",)
        assert self.table.names(Difficulty.HARD) == ("mid",)
        assert PartModels().names(Difficulty.HARD) == ()

    def test_only_what_the_deployment_has(self) -> None:
        assert self.table.known(["open", "mid"]).names(Difficulty.SIMPLE) == ("open",)
        assert self.table.missing(["open", "mid"]) == ("small",)

    def test_a_failed_part_moves_up_until_there_is_nothing_stronger(self) -> None:
        assert Difficulty.SIMPLE.stronger is Difficulty.MEDIUM
        assert Difficulty.READING.stronger is Difficulty.MEDIUM
        assert Difficulty.MEDIUM.stronger is Difficulty.HARD
        assert Difficulty.HARD.stronger is None
