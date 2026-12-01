"""``package_workspace``: a cloud project task with no repository is delivered as a ZIP
(owner decision D-4, audit COMP-004, ADR-063).

The real sandbox tools over the in-memory runner (real files in a temp directory, real commands)
and the real artifact store over the in-memory cache.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tasks.artifacts import TaskArtifactStore, build_workspace_zip
from aura_core.tools.coding import build_sandbox_tools

OWNER = "pack-owner"
TASK = "3f2a9c1e-0000-4000-8000-000000000001"


def _ctx(task_id: str | None = TASK) -> ToolContext:
    return ToolContext(user_id=UserId(OWNER), correlation_id="c-pack", deadline_s=60.0,
                       capabilities=("engineer_agent",),
                       metadata={"task_id": task_id,
                                 "delivery": {"mode": "zip", "target": "cloud", "repo": None, "base": None}})


@pytest.fixture
def rig(container):
    runner = InMemorySandboxRunner()
    store = TaskArtifactStore(container.cache_backend, ttl_s=3600)
    tools = {t.spec.name: t for t in build_sandbox_tools(runner, task_artifacts=store)}
    return runner, store, tools


async def _write(tools, path: str, content: str) -> None:
    await tools["write_file"].execute({"path": path, "content": content}, _ctx())


def _members(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name).decode("utf-8") for name in archive.namelist()}


async def test_package_zips_the_workspace_text_files(rig) -> None:
    runner, store, tools = rig
    await _write(tools, "app.py", "def add(a, b):\n    return a + b\n")
    await _write(tools, "src/util/helpers.py", "X = 'مرحبا'\n")
    summary = await tools["package_workspace"].execute({}, _ctx())
    assert "files=2" in summary
    data, meta = await store.get(OWNER, TASK)
    assert _members(data) == {"app.py": "def add(a, b):\n    return a + b\n",
                              "src/util/helpers.py": "X = 'مرحبا'\n"}
    assert meta["files"] == 2 and meta["skipped"] == [] and meta["bytes"] == len(data)
    assert meta["name"].endswith(".zip")


async def test_excluded_directories_are_left_out(rig) -> None:
    runner, store, tools = rig
    await _write(tools, "main.js", "console.log(1)\n")
    for path in ("node_modules/x/index.js", ".git/config", "__pycache__/a.txt", ".venv/b.txt"):
        await _write(tools, path, "noise\n")
    await tools["package_workspace"].execute({}, _ctx())
    data, _ = await store.get(OWNER, TASK)
    assert list(_members(data)) == ["main.js"]


async def test_binary_files_are_listed_as_skipped(rig) -> None:
    runner, store, tools = rig
    await _write(tools, "readme.md", "# hi\n")
    (root,) = runner._scratch_dirs.values()
    (root / "logo.bin").write_bytes(b"\xff\xd8\xff\x00binary")
    summary = await tools["package_workspace"].execute({}, _ctx())
    data, meta = await store.get(OWNER, TASK)
    assert list(_members(data)) == ["readme.md"]
    assert meta["skipped"] == ["logo.bin"] and "logo.bin" in summary


async def test_over_the_limits_nothing_is_stored(container) -> None:
    runner = InMemorySandboxRunner()
    store = TaskArtifactStore(container.cache_backend, ttl_s=3600)
    tools = {t.spec.name: t for t in build_sandbox_tools(
        runner, task_artifacts=store, package_limits={"max_files": 2, "max_source_bytes": 10_000_000,
                                                      "max_zip_bytes": 10_000_000})}
    for name in ("a.txt", "b.txt", "c.txt"):
        await tools["write_file"].execute({"path": name, "content": "x\n"}, _ctx())
    with pytest.raises(ToolExecutionError, match="more than 2 files"):
        await tools["package_workspace"].execute({}, _ctx())
    assert await store.meta(OWNER, TASK) is None


async def test_without_a_task_it_explains_and_stores_nothing(rig) -> None:
    runner, store, tools = rig
    await _write(tools, "a.txt", "x\n")
    with pytest.raises(ToolExecutionError, match="project task"):
        await tools["package_workspace"].execute({}, _ctx(task_id=None))


async def test_it_refuses_on_a_paired_desktop(container) -> None:
    class Paired:
        async def resolve(self, user_id):
            return object()

    store = TaskArtifactStore(container.cache_backend, ttl_s=3600)
    tools = {t.spec.name: t for t in build_sandbox_tools(
        InMemorySandboxRunner(), task_artifacts=store, host_agent_registry=Paired())}
    with pytest.raises(ToolExecutionError, match="folder"):
        await tools["package_workspace"].execute({}, _ctx())


def test_the_zip_is_deterministic() -> None:
    files = [("b.txt", "2"), ("a.txt", "1")]
    assert build_workspace_zip(files) == build_workspace_zip(list(reversed(files)))
