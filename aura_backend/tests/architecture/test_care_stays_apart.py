"""System care only looks (ADR-093): its runner reaches no model, no tool, no kernel and no container, and every file of
the product has a place on its map."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aura_core.care.parts import MODULES, is_product_file, part_of_file

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
_FORBIDDEN = {"kernel", "tools", "llm", "execution", "planning", "agents", "reasoning", "container", "safety", "memory",
              "rag", "knowledge", "learning", "tasks", "celery", "celery_app"}


def _loaded(code: str) -> set[str]:
    env = {**os.environ, "AURA_DATABASE_URL": "postgresql://nobody@127.0.0.1:1/none", "AURA_CARE_RAILWAY_TOKEN": "t",
           "AURA_CARE_GITHUB_REPO": "o/r", "AURA_CARE_GATEWAY_URL": "https://api.example.com"}
    done = subprocess.run([sys.executable, "-c", code + "\nimport sys\nprint('\\n'.join(sys.modules))"], cwd=BACKEND,
                          env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return {m for m in done.stdout.split() if (m.split(".") + [""])[1 if m.startswith("aura_core.") else 0] in _FORBIDDEN}


def test_the_runner_loads_nothing_that_could_act() -> None:
    """Loaded for real, in a process of its own, as the service starts it. The adapters package always brings a few
    modules of its own (a vector comparison from ``llm``); the runner must add nothing to them."""
    always = _loaded("import aura_core.adapters")
    assert not {m for m in always if m.split(".")[1] in {"kernel", "tools", "container", "execution", "planning"}}
    assert _loaded("import care_service\nfrom aura_core.config.settings import AuraSettings\n"
                   "care_service.build_runner(AuraSettings.from_env())") <= always


def test_the_care_package_names_no_acting_layer() -> None:
    for path in sorted((BACKEND / "aura_core" / "care").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 2:
                assert (node.module or "").split(".")[0] in {"domain", "ports"}, f"{path.name}: {node.module}"


def _tracked() -> list[str]:
    done = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True)
    if done.returncode != 0 or not done.stdout:
        pytest.skip("not a Git checkout")
    return done.stdout.splitlines()


def test_every_part_of_the_map_has_files() -> None:
    files = [f for f in _tracked() if is_product_file(f)]
    if not any(f.startswith("aura_client/") for f in files):
        pytest.skip("not the whole repository")
    used = {part_of_file(f) for f in files}
    parts = [p.key for m in MODULES for p in m.parts]
    assert len(parts) == len(set(parts)) == 92
    assert [p for p in parts if p not in used] == []
