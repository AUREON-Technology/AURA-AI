"""Reasoning paths: the same item answered through different mechanisms, for like-for-like comparison.

A path is data: a prompt wrapper, AURA request overrides, and a sample count. Nothing asks the model to
reveal hidden chain-of-thought; ``cot`` asks for brief *visible* working and the grader ignores it
(only the ``ANSWER:`` line and any machine-checked artefact earn credit).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Path:
    name: str
    description: str
    wrapper: str = "{prompt}"
    overrides: dict = field(default_factory=dict)      # extra /chat fields
    samples: int = 1
    temperature: float | None = None
    needs: tuple[str, ...] = ()                         # capabilities that must exist or the path is reported untested


PATHS: dict[str, Path] = {p.name: p for p in [
    Path("direct", "Single answer, AURA tools/knowledge/memory off",
         overrides={"use_tools": False, "use_knowledge": False, "use_memory": False}),
    Path("cot", "Brief visible working, then ANSWER (working is not graded)",
         wrapper="Work through this briefly, step by step, then give the final line.\n\n{prompt}",
         overrides={"use_tools": False, "use_knowledge": False, "use_memory": False}),
    Path("self_consistency", "5 samples at T=0.7, majority ANSWER",
         overrides={"use_tools": False, "use_knowledge": False, "use_memory": False}, samples=5, temperature=0.7),
    Path("tot", "Propose three candidate answers, check each against the premises, then commit",
         wrapper=("Consider three different candidate answers. For each, test it against the premises and say "
                  "in one line whether it survives. Then commit to the surviving one.\n\n{prompt}"),
         overrides={"use_tools": False, "use_knowledge": False, "use_memory": False}),
    Path("tool_assisted", "AURA with tools enabled, planning on",
         overrides={"use_tools": True, "use_knowledge": False, "use_memory": False, "plan_mode": "auto"}),
    Path("rag", "AURA with knowledge retrieval enabled",
         overrides={"use_tools": False, "use_knowledge": True, "use_memory": False}),
    Path("memory", "AURA with memory enabled",
         overrides={"use_tools": False, "use_knowledge": False, "use_memory": True}),
    Path("full_agentic", "Full AURA: tools, knowledge, memory, planning",
         overrides={"use_tools": True, "use_knowledge": True, "use_memory": True, "plan_mode": "auto"}),
]}


def get(name: str) -> Path:
    try:
        return PATHS[name]
    except KeyError:
        raise ValueError(f"unknown reasoning path {name!r}; choose from {sorted(PATHS)}") from None
