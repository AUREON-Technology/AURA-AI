"""The private tunnel to Velvet's database (``deploy/velvet-link``) never runs open.

The service has a public address, so what matters is what its start script refuses and the single door
its one login may use. Stand-ins for its four programs record how they were started; no network is
involved. ``deploy/velvet-link/smoke.sh`` runs the real ones in CI.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

_LINK = Path(__file__).resolve().parents[3] / "deploy" / "velvet-link"
_COMPOSE = (_LINK / "velvet-server" / "docker-compose.yml").read_text(encoding="utf-8")
_HASH = "$6$abcdefgh12345678$" + "Zz9./" * 17 + "a"

# Each stand-in keeps its arguments, its environment and every file it was given, then stops, which
# makes the start script stop too.
_STAND_IN = """#!/bin/sh
me="$(basename "$0")"
env > "$OUT/$me.env"
for arg in "$@"; do
    echo "$arg" >> "$OUT/$me.args"
    if [ -f "$arg" ]; then cp "$arg" "$OUT/$(basename "$arg")"; stat -c %a "$arg" > "$OUT/$(basename "$arg").mode"; fi
done
if [ "$me" = nginx ]; then cp "$(sed -n 's/.*auth_basic_user_file \\(.*\\);/\\1/p' "$OUT/nginx.conf")" "$OUT/login"; fi
"""


def _start(tmp_path: Path, **variables: str) -> subprocess.CompletedProcess[str]:
    programs = tmp_path / "bin"
    programs.mkdir()
    for name in ("chisel", "nginx", "stunnel", "openssl"):
        (programs / name).write_text(_STAND_IN)
        (programs / name).chmod(0o755)
    env = {"PATH": f"{programs}:{os.environ['PATH']}", "OUT": str(tmp_path), "TMPDIR": str(tmp_path)}
    return subprocess.run(["sh", str(_LINK / "entrypoint.sh")], env=env | variables,
                          capture_output=True, text=True, timeout=30)


def test_the_login_can_open_the_database_port_and_nothing_else(tmp_path: Path) -> None:
    done = _start(tmp_path, LINK_LOGIN_HASH=_HASH)
    assert "one of its programs stopped" in done.stderr

    [door] = json.loads((tmp_path / "users.json").read_text())["velvet:velvet"]
    assert re.search(door, "R:127.0.0.1:5433")
    for other in ("R:127.0.0.1:54330", "R:0.0.0.0:5433", "R:0.0.0.0:5432", "R:127.0.0.1:1080", "socks",
                  "postgres.railway.internal:5432", "redis.railway.internal:6379", "R:127a0b0c1:5433"):
        assert not re.search(door, other), other

    args = (tmp_path / "chisel.args").read_text().split()
    assert args[0] == "server" and "--reverse" in args and "--auth" not in args
    # Its own login is no secret, so it may only listen where nginx can reach it.
    assert args[args.index("--host") + 1] == "127.0.0.1"


def test_everything_but_the_health_check_needs_the_login(tmp_path: Path) -> None:
    _start(tmp_path, LINK_LOGIN_HASH=_HASH)
    assert (tmp_path / "login").read_text() == f"velvet:{_HASH}\n"

    conf = (tmp_path / "nginx.conf").read_text()
    places = dict(re.findall(r"location (.+?) \{(.*?)\}", conf, re.S))
    assert set(places) == {"= /health", "/"}
    assert "auth_basic velvet-link;" in places["/"] and "auth_basic_user_file" in places["/"]
    assert "auth_basic off" not in conf
    assert (tmp_path / "nginx.conf.mode").read_text().strip() == "600"


def test_aura_gets_an_encrypted_connection_on_both_kinds_of_address(tmp_path: Path) -> None:
    _start(tmp_path, LINK_LOGIN_HASH=_HASH)
    conf = (tmp_path / "stunnel.conf").read_text().splitlines()
    assert {"accept = :::5432", "connect = 127.0.0.1:5433", "protocol = pgsql"} <= set(conf)


def test_the_hash_reaches_neither_the_log_nor_a_program(tmp_path: Path) -> None:
    done = _start(tmp_path, LINK_LOGIN_HASH=_HASH, AUTH="someone:else")
    seen = done.stdout + done.stderr
    for name in ("chisel", "nginx", "stunnel", "openssl"):
        seen += (tmp_path / f"{name}.env").read_text() + (tmp_path / f"{name}.args").read_text()
    assert _HASH not in seen and "someone:else" not in seen


@pytest.mark.parametrize("value", [
    None,
    "",
    "a1" * 32,  # a password in place of its hash
    _HASH[:-1],
    _HASH + "a",
    "$1$" + _HASH[3:],
    _HASH + "\nother:" + _HASH,
    _HASH.replace("Zz", ";{", 1),
])
def test_it_refuses_to_start_without_a_whole_hash(tmp_path: Path, value: str | None) -> None:
    done = _start(tmp_path, **({} if value is None else {"LINK_LOGIN_HASH": value}))
    assert done.returncode == 1
    assert not list(tmp_path.glob("*.args")), "a program was started"
    assert not value or value not in done.stderr


def test_both_ends_run_the_same_pinned_programs() -> None:
    service = re.findall(r"^FROM (\S+)", (_LINK / "Dockerfile").read_text(encoding="utf-8"), re.M)
    velvet = re.findall(r"^\s*image: (\S+)", _COMPOSE, re.M)
    assert all("@sha256:" in image for image in service + velvet)
    assert set(velvet) == set(service)


def test_velvets_end_opens_no_port_and_uses_the_one_door() -> None:
    assert "ports:" not in _COMPOSE
    assert "https://velvet-link.aureon-ai.tech R:127.0.0.1:5433:velvet_postgres:5432" in _COMPOSE


def test_velvets_end_shows_the_hash_and_never_the_password() -> None:
    shown = re.findall(r"^\s*echo (.+)$", _COMPOSE, re.M)
    assert shown == ['"LINK_LOGIN_HASH=$$(cat /login/hash)"']
