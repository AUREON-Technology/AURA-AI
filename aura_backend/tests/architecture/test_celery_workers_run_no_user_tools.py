"""Celery workers never run a user's tools or turns (ADR-061, per-user tool share).

The per-user tool share lives in ``ToolRegistry.execute`` and is per process. It matters on the
Celery side only if a Celery task can reach a tool. The code says it cannot, and this pins that,
so adding such a path fails here and gets a deliberate look (ownership, the share, and the
worker's own registry) instead of slipping in:

* ``tasks.py`` / ``celery_app.py`` never name the tool registry, the kernel, the agent task queue
  or background delegation;
* the only thing that puts a user's task into the agent task queue is the HTTP route
  (``api/agent_tasks.py``); the queue holds ``_pending`` in memory, so a worker's queue, which
  ``startup()`` does start, has nothing to run;
* the only constructor of the queue's ``KernelTaskRunner`` is the container;
* a container built the way a worker builds one runs no turn and executes no tool.
"""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
CORE = BACKEND / "aura_core"
CELERY_ENTRY = [BACKEND / "tasks.py", BACKEND / "celery_app.py"]

#: Names that mean "run a user's tool or turn".
_FORBIDDEN_IN_CELERY = re.compile(
    r"\.tools\b|tools\.execute|execute_many|ToolRegistry|\bkernel\b|AIKernel|TurnRequest|"
    r"task_queue|agent_tasks|AgentTaskQueue|KernelTaskRunner|delegate_to_agent|ExecutionEngine"
)


def test_celery_entry_points_do_not_name_the_tool_registry_the_kernel_or_the_task_queue() -> None:
    offenders = {}
    for path in CELERY_ENTRY:
        # attribute chains matter (`container.kernel`): scan the source minus docstrings and comments
        source = "\n".join(
            line.split("#", 1)[0] for line in path.read_text(encoding="utf-8").splitlines())
        tree = ast.parse(path.read_text(encoding="utf-8"))
        doc_lines: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                body = getattr(node, "body", [])
                if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                    doc_lines.update(range(body[0].lineno, body[0].end_lineno + 1))
        code = "\n".join(l for i, l in enumerate(source.splitlines(), 1) if i not in doc_lines)
        hits = sorted({m.group(0) for m in _FORBIDDEN_IN_CELERY.finditer(code)})
        if hits:
            offenders[path.name] = hits
    assert not offenders, f"a Celery entry point now reaches the tool or turn machinery: {offenders}"


def _call_sites(attr_names: set[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in sorted(CORE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                if name in attr_names:
                    owner = ast.unparse(fn.value) if isinstance(fn, ast.Attribute) else ""
                    found.setdefault(path.relative_to(CORE).as_posix(), []).append(f"{owner}.{name}")
    return found


def test_only_the_http_route_puts_a_users_task_into_the_agent_task_queue() -> None:
    sites = {
        path: [c for c in calls if c.endswith("queue.submit")]
        for path, calls in _call_sites({"submit"}).items()
    }
    sites = {p: c for p, c in sites.items() if c}
    assert set(sites) == {"api/agent_tasks.py"}, sites


def test_the_kernel_task_runner_is_built_only_by_the_container() -> None:
    sites = _call_sites({"KernelTaskRunner"})
    assert set(sites) == {"container.py"}, sites


def test_a_worker_never_imports_the_http_layer() -> None:
    for path in CELERY_ENTRY:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
            elif isinstance(node, ast.Import):
                modules.extend(a.name for a in node.names)
            assert not [m for m in modules if m.startswith(("aura_core.api", "aura_service"))], (path.name, modules)


async def test_a_container_built_the_way_a_worker_builds_it_runs_no_turn_and_no_tool() -> None:
    """``tasks._ensure_worker_container`` calls ``build_container`` then ``startup()``, which starts
    the agent task queue's loops. With nothing ever submitted to it, the loops run nothing."""
    from aura_core.config import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    executed: list[str] = []
    real_execute = container.tools.execute

    async def spy(call, context, *args, **kwargs):  # noqa: ANN001
        executed.append(call.name)
        return await real_execute(call, context, *args, **kwargs)

    container.tools.execute = spy  # type: ignore[method-assign]
    await container.startup()
    try:
        await asyncio.sleep(1.2)  # a few loop ticks
        if container.task_queue is not None:
            assert container.task_queue.stats()["running"] == 0
            assert container.task_queue.stats()["queued"] == 0
        assert executed == []
    finally:
        await container.shutdown()
