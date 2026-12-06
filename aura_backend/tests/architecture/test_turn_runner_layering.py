"""ADR-072 WP-02: the server-run turn runner lives in ``kernel/`` and may reach only ``domain`` and
``ports`` (and its kernel neighbours). It must not import adapters, the API or the container --
``container.py`` is where concrete meets abstract."""

from __future__ import annotations

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "aura_core"
FORBIDDEN = ("adapters", "api", "container")


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom):
            parts = (node.module or "").split(".")
            if node.level == 0 and parts[0] == "aura_core":
                parts = parts[1:]
            elif node.level > 1:
                pass  # `from ..x import` -> first part is the sibling package
            elif node.level == 1:
                parts = ["kernel", *parts]
            if parts and parts[0]:
                roots.add(parts[0])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                roots.add(parts[1] if parts[0] == "aura_core" and len(parts) > 1 else parts[0])
    return roots


def test_runner_module_respects_layering():
    roots = _imported_roots(CORE / "kernel" / "turn_runner.py")
    assert roots, "the import parser found nothing; the test would pass vacuously"
    assert not roots & set(FORBIDDEN), sorted(roots & set(FORBIDDEN))
    assert {"domain", "ports"} <= roots


def test_run_domain_and_port_are_inner_layers():
    for rel in ("domain/turn_runs.py", "ports/turn_runs.py"):
        assert not _imported_roots(CORE / rel) & set(FORBIDDEN), rel
