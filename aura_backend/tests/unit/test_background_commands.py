"""Background commands (ADR-085, owner pick 9): start, read, list, stop, the three-job limit and the idle stop.

Real ``sh`` in a temporary folder through a minimal runner, so the scripts the tools send are the ones tested.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.ports.runtime import ToolContext
from aura_core.tools.background_commands import build_background_job_tools, start_script

pytestmark = pytest.mark.skipif(shutil.which("sh") is None or os.name == "nt", reason="needs a POSIX sh")


class LocalRunner:
    def __init__(self, root: str) -> None:
        self.root = root

    async def run(self, handle, argv, *, timeout_s: float = 20.0):
        proc = await asyncio.to_thread(subprocess.run, argv, cwd=self.root, capture_output=True, text=True,
                                       timeout=timeout_s)
        return SimpleNamespace(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)


class Sessions:
    async def handle(self, context):
        return None


@pytest.fixture
def tools(tmp_path):
    built = {t.spec.name: t for t in build_background_job_tools(LocalRunner(str(tmp_path)), Sessions())}
    yield built, tmp_path
    subprocess.run(["sh", "-c", "for p in .aura/jobs/*.pid; do [ -e \"$p\" ] && touch \"${p%.pid}.stop\"; done; "
                    "for p in .aura/jobs/*.pid; do [ -e \"$p\" ] && kill -KILL -$(cat $p) 2>/dev/null; done; true"],
                   cwd=tmp_path)


def ctx() -> ToolContext:
    return ToolContext(user_id=UserId("alice"), correlation_id="c", deadline_s=30.0)


async def call(tool, **args):
    return json.loads(await tool.execute(args, ctx()))


async def wait_for(pred, seconds=10.0):
    for _ in range(int(seconds * 10)):
        if await pred():
            return True
        await asyncio.sleep(0.1)
    return False


async def test_start_read_and_finish(tools) -> None:
    t, _ = tools
    started = await call(t["start_background_command"], command="echo one; sleep 1; echo two; exit 7")
    jid = started["job_id"]

    async def done():
        return not (await call(t["read_background_output"], job_id=jid))["running"]

    assert await wait_for(done, 20)
    out = await call(t["read_background_output"], job_id=jid)
    assert out["output"] == "one\ntwo\n" and out["exit_code"] == 7 and out["next_offset"] == 8
    more = await call(t["read_background_output"], job_id=jid, offset=4)
    assert more["output"] == "two\n"
    listed = await call(t["list_background_commands"])
    assert listed["jobs"][0]["id"] == jid and listed["jobs"][0]["command"].startswith("echo one")


async def test_stop_ends_the_job_and_its_children(tools) -> None:
    t, _ = tools
    jid = (await call(t["start_background_command"], command="sleep 300 & sleep 300; echo never"))["job_id"]
    stopped = await call(t["stop_background_command"], job_id=jid)
    assert stopped["stopped"]
    assert (await call(t["read_background_output"], job_id=jid))["running"] is False
    assert "never" not in (await call(t["read_background_output"], job_id=jid))["output"]


async def test_at_most_three_run_at_once(tools) -> None:
    t, _ = tools
    for _ in range(3):
        await call(t["start_background_command"], command="sleep 300")
    with pytest.raises(ToolExecutionError, match="already running"):
        await t["start_background_command"].execute({"command": "sleep 300"}, ctx())


async def test_a_made_up_job_id_is_refused(tools) -> None:
    t, _ = tools
    for bad in ("../../etc/passwd", "j1; rm -rf /", "jZZZZZZZZZZ"):
        with pytest.raises(ToolExecutionError):
            await t["read_background_output"].execute({"job_id": bad}, ctx())
    with pytest.raises(ToolExecutionError, match="no background command"):
        await t["stop_background_command"].execute({"job_id": "j0123456789"}, ctx())


def test_the_command_is_an_argument_not_script_text() -> None:
    script = start_script("j0123456789", "echo '$(id)'; x")
    assert "'echo '\"'\"'$(id)'\"'\"'; x'" in script


async def test_the_watcher_stops_a_job_nobody_reads(tools, monkeypatch) -> None:
    t, root = tools
    jid = (await call(t["start_background_command"], command="sleep 300"))["job_id"]
    # Age the heartbeat past the idle window; the watcher checks every 5 seconds.
    subprocess.run(["touch", "-t", "202001010000", f".aura/jobs/{jid}.hb"], cwd=root, check=True)
    exit_file = root / ".aura" / "jobs" / f"{jid}.exit"

    async def ended():
        return exit_file.exists()

    assert await wait_for(ended, 20)
    assert "without a read" in (root / ".aura" / "jobs" / f"{jid}.log").read_text()
