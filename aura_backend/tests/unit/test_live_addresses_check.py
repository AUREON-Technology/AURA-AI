"""No workflow publishes a build made for an address that is not live (scripts/check-live-addresses.sh)."""
from __future__ import annotations

import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Iterator

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
CHECK = ROOT / "scripts/check-live-addresses.sh"
SITE = {"origin": ""}


class _Live(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200 if self.path in ("/health/live", "/healthz") else 404)
        self.end_headers()

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        if self.headers.get("Origin") == SITE["origin"]:
            self.send_header("Access-Control-Allow-Origin", SITE["origin"])
        self.end_headers()

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def live() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), _Live)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    SITE["origin"] = f"http://127.0.0.1:{server.server_port}"
    yield SITE["origin"]
    server.shutdown()


def _check(*urls: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(CHECK), *urls], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "CHECK_TRIES": "1", "NO_PROXY": "*"})


DEAD = "http://127.0.0.1:9"


def test_live_addresses_pass(live: str) -> None:
    assert _check(live).returncode == 0
    assert _check(live, live).returncode == 0


def test_a_dead_server_or_site_stops_the_build(live: str) -> None:
    for urls, named in (((DEAD,), DEAD), ((DEAD, live), DEAD), ((live, DEAD), DEAD)):
        run = _check(*urls)
        assert run.returncode == 1 and f"::error::{named} is not live" in run.stdout


def test_a_site_the_server_does_not_allow_stops_the_build(live: str) -> None:
    allowed, SITE["origin"] = SITE["origin"], "https://another.example"
    run = _check(live, allowed)
    assert run.returncode == 1 and "ALLOWED_ORIGINS" in run.stdout


@pytest.mark.parametrize("name,jobs", [
    ("web-app-main-channel", ("build",)), ("desktop-main-channel", ("build", "deploy-web")),
    ("desktop-package", ("package-windows", "package-linux")), ("release-train", ("gate",)),
    ("release-apk", ("build-release-apk", "build-signed-aab")),
])
def test_every_publishing_workflow_checks_first(name: str, jobs: tuple[str, ...]) -> None:
    workflow = yaml.safe_load((ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8"))
    for job in jobs:
        steps = workflow["jobs"][job]["steps"]
        assert "check-live-addresses.sh" in str(steps[1].get("run")), (job, steps[1])
