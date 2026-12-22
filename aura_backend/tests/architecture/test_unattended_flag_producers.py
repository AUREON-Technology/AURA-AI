"""Who may say a run is unattended (FR-TL-04, SEC-TL-06, ADR-077 sections 1 and 6).

``ToolContext.unattended`` lets a pre-approved tool run on a tainted turn. It is a fact the *runner* sets,
never something a request, a header or a model can claim. So the places in ``aura_core`` that pass it must
be a short, named list, and that list is empty until the runner for schedules and triggers exists
(WP-AG-07/08, KAN-284). When it does, it adds itself here on purpose, in the same change, citing ADR-077.

A new producer anywhere else fails this test, and so does a listed one that no longer passes the flag.
"""

from __future__ import annotations

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "aura_core"

#: Module paths (relative to aura_core) that may construct a ToolContext with ``unattended=``. Empty today.
UNATTENDED_PRODUCERS: frozenset[str] = frozenset()

#: Where the field is declared and read, not produced.
DECLARATION_ONLY = frozenset({"ports/runtime.py", "tools/policy.py", "tools/registry.py"})


def _passes_unattended(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Call)
            and any(kw.arg == "unattended" for kw in node.keywords)]


def _found() -> dict[str, list[int]]:
    found = {}
    for path in CORE.rglob("*.py"):
        rel = path.relative_to(CORE).as_posix()
        if rel in DECLARATION_ONLY:
            continue
        lines = _passes_unattended(path)
        if lines:
            found[rel] = lines
    return found


def test_only_a_listed_runner_passes_the_unattended_flag() -> None:
    unlisted = {rel: lines for rel, lines in _found().items() if rel not in UNATTENDED_PRODUCERS}
    assert not unlisted, (
        f"{unlisted} pass ToolContext(unattended=...). Only the runner for schedules and triggers may "
        "(ADR-077 section 1, condition 1): add it to UNATTENDED_PRODUCERS in the change that introduces it, "
        "with a test that a request cannot reach it."
    )


def test_a_listed_producer_still_passes_it() -> None:
    stale = sorted(UNATTENDED_PRODUCERS - set(_found()))
    assert not stale, f"{stale} no longer pass the flag: remove them from UNATTENDED_PRODUCERS"


def test_the_registry_and_policy_only_read_the_flag() -> None:
    for rel in ("tools/policy.py", "tools/registry.py"):
        assert not _passes_unattended(CORE / rel), f"{rel} must read the flag, never construct a context with it"
