"""deploy/scripts/verify_live_migration.py: the live-schema evidence record (KAN-88).

The repository head is checked against Alembic's own answer, and the verifier is run against a
local stub gateway shaped like /health/ready and /health/version.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_SPEC = importlib.util.spec_from_file_location("verify_live_migration", ROOT / "deploy/scripts/verify_live_migration.py")
mod = importlib.util.module_from_spec(_SPEC)
sys.modules["verify_live_migration"] = mod
_SPEC.loader.exec_module(mod)


def test_repo_head_matches_what_alembic_says():
    from services.schema_readiness import expected_head

    assert mod.repo_head() == expected_head()


def test_two_heads_are_refused(tmp_path):
    (tmp_path / "a.py").write_text('revision = "0001"\ndown_revision = None\n')
    (tmp_path / "b.py").write_text('revision: str = "0002"\ndown_revision: str | None = "0001"\n')
    assert mod.repo_head(tmp_path) == "0002"
    (tmp_path / "c.py").write_text('revision = "0003"\ndown_revision = "0001"\n')
    try:
        mod.repo_head(tmp_path)
    except ValueError as exc:
        assert "exactly one" in str(exc)
    else:
        raise AssertionError("a forked history was accepted")


def _ready(revision, healthy=True):
    return (200 if healthy else 503, {"healthy": healthy, "checks": {"schema": {"healthy": healthy, "revision": revision}}})


VERSION = (200, {"git_sha": "abcdef1234567890", "deployment_id": "d1", "build_time": "t", "git_ref": "main", "app_version": "1"})


def test_a_gateway_at_the_head_is_verified():
    result = mod.evaluate(_ready("0045"), VERSION, "0045", "abcdef1234")
    assert result["ok"] and "VERIFIED" in mod.render(result, base_url="u", operator="o", when="t")


def test_a_stale_or_unhealthy_schema_is_not_verified():
    behind = mod.evaluate(_ready("0044", healthy=False), VERSION, "0045", None)
    assert not behind["ok"]
    assert "NOT VERIFIED" in mod.render(behind, base_url="u", operator="", when="t")
    assert not mod.evaluate(_ready("0044"), VERSION, "0045", None)["ok"], "healthy but not at the head"


def test_a_missing_schema_check_or_wrong_build_fails():
    assert not mod.evaluate((200, {"healthy": True}), VERSION, "0045", None)["ok"]
    assert not mod.evaluate(_ready("0045"), VERSION, "0045", "ffffffffff")["ok"]


def test_end_to_end_against_a_stub_gateway(capsys):
    head = mod.repo_head()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            ready = self.path == "/health/ready"
            body = {"healthy": False, "checks": {"schema": {"healthy": False, "revision": "0001"}}} if ready else VERSION[1]
            data = json.dumps(body).encode()
            self.send_response(503 if ready else 200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        assert mod.main([url]) == 1, "a 503 with a stale revision is read, and fails"
        out = capsys.readouterr().out
        assert "NOT VERIFIED" in out and "`0001`" in out and head in out
    finally:
        server.shutdown()
    assert mod.main(["http://127.0.0.1:1"]) == 2
