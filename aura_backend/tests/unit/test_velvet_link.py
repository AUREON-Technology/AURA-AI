"""The private tunnel to Velvet's database (``deploy/velvet-link``) never runs open.

The service has a public address, so what matters is what its start script refuses and the single door
its one login may use. A stand-in for Chisel records how it was started; no network is involved.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

_LINK = Path(__file__).resolve().parents[3] / "deploy" / "velvet-link"
_PASSWORD = "a1" * 32
_KEY = "ck-test"

_STAND_IN = """#!/bin/sh
while [ "$#" -gt 0 ]; do
    if [ "$1" = --authfile ]; then cp "$2" "$OUT/users.json"; stat -c %a "$2" > "$OUT/mode"; fi
    echo "$1" >> "$OUT/args"; shift
done
env > "$OUT/env"
"""


def _start(tmp_path: Path, **variables: str) -> subprocess.CompletedProcess[str]:
    stand_in = tmp_path / "bin" / "chisel"
    stand_in.parent.mkdir()
    stand_in.write_text(_STAND_IN)
    stand_in.chmod(0o755)
    env = {"PATH": f"{stand_in.parent}:{os.environ['PATH']}", "OUT": str(tmp_path), "TMPDIR": str(tmp_path)}
    return subprocess.run(["sh", str(_LINK / "entrypoint.sh")], env=env | variables,
                          capture_output=True, text=True, timeout=30)


def test_the_login_can_open_the_database_port_and_nothing_else(tmp_path: Path) -> None:
    done = _start(tmp_path, LINK_KEY=_KEY, LINK_PASSWORD=_PASSWORD)
    assert done.returncode == 0, done.stderr

    users = json.loads((tmp_path / "users.json").read_text())
    assert list(users) == [f"velvet:{_PASSWORD}"]
    [door] = users[f"velvet:{_PASSWORD}"]
    assert re.search(door, "R:0.0.0.0:5432")
    for other in ("R:0.0.0.0:54321", "R:0.0.0.0:6379", "R:127.0.0.1:1080", "socks",
                  "postgres.railway.internal:5432", "redis.railway.internal:6379", "R:0a0b0c0:5432"):
        assert not re.search(door, other), other

    args = (tmp_path / "args").read_text().split()
    assert args[0] == "server" and "--reverse" in args and "--auth" not in args
    assert (tmp_path / "mode").read_text().strip() == "600"


def test_the_password_reaches_neither_the_log_nor_the_process(tmp_path: Path) -> None:
    done = _start(tmp_path, LINK_KEY=_KEY, LINK_PASSWORD=_PASSWORD, AUTH="someone:else")
    seen = done.stdout + done.stderr + (tmp_path / "env").read_text() + (tmp_path / "args").read_text()
    assert _PASSWORD not in seen and "someone:else" not in seen
    assert f"CHISEL_KEY_FILE={_KEY}" in (tmp_path / "env").read_text()


@pytest.mark.parametrize("variables", [
    {},
    {"LINK_KEY": _KEY},
    {"LINK_PASSWORD": _PASSWORD},
    {"LINK_KEY": "not-a-key", "LINK_PASSWORD": _PASSWORD},
    {"LINK_KEY": _KEY, "LINK_PASSWORD": "short"},
    {"LINK_KEY": _KEY, "LINK_PASSWORD": 'x": [""], "' + _PASSWORD},
])
def test_it_refuses_to_start_without_both_secrets(tmp_path: Path, variables: dict[str, str]) -> None:
    done = _start(tmp_path, **variables)
    assert done.returncode == 1
    assert not (tmp_path / "args").exists()
    assert _PASSWORD not in done.stderr


def test_both_ends_run_the_same_pinned_program() -> None:
    server = re.findall(r"^FROM (\S+)", (_LINK / "Dockerfile").read_text(), re.M)
    client = re.findall(r"^\s*image: (\S+)", (_LINK / "velvet-server" / "docker-compose.yml").read_text(), re.M)
    assert all("@sha256:" in image for image in server + client)
    assert client == [server[0]]


def test_velvets_end_opens_no_port_and_uses_the_one_door() -> None:
    compose = (_LINK / "velvet-server" / "docker-compose.yml").read_text()
    assert "ports:" not in compose
    assert "- R:0.0.0.0:5432:velvet_postgres:5432" in compose
    assert "- https://velvet-link.aureon-ai.tech" in compose
