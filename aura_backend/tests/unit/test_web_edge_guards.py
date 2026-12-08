"""Edge guards for the web service: cache policy, gzip types, the app CSP, the build-time host check."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = (ROOT / "aura_web/nginx/default.conf.template").read_text(encoding="utf-8")
CSP_FILE = ROOT / "aura_web/nginx/security-headers-app.conf"
CHECK = ROOT / "scripts/check-web-backend-csp.sh"


def _csp(text: str | None = None) -> str:
    text = text if text is not None else CSP_FILE.read_text(encoding="utf-8")
    m = re.search(r'Content-Security-Policy\s+"([^"]*)"', text)
    assert m, "no Content-Security-Policy header"
    return m.group(1)


def _directive(name: str) -> list[str]:
    for part in _csp().split(";"):
        tokens = part.split()
        if tokens and tokens[0] == name:
            return tokens[1:]
    raise AssertionError(f"no {name} directive")


def test_app_script_src_has_no_unsafe_inline() -> None:
    assert "'unsafe-inline'" not in _directive("script-src")
    assert "'unsafe-eval'" not in _directive("script-src")


def test_unversioned_assets_are_revalidated_not_cached_for_a_day() -> None:
    block = re.search(r"location ~ \^/app/\(canvaskit\|assets\|icons\)/ \{(.*?)\n    \}", TEMPLATE, re.S)
    assert block, "the canvaskit|assets|icons location is missing"
    assert 'Cache-Control "no-cache"' in block.group(1)
    assert "max-age" not in block.group(1)


def test_gzip_covers_binary_assets() -> None:
    types = re.search(r"gzip_types\s+([^;]*);", TEMPLATE).group(1).split()
    assert "application/octet-stream" in types


def _run(url: str, csp: Path = CSP_FILE) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(CHECK), url, str(csp)], capture_output=True, text=True)


def test_build_check_accepts_the_default_backend() -> None:
    assert _run("https://api.aureon-ai.tech").returncode == 0


@pytest.mark.parametrize("url", ["https://evil.example.com", "https://api.aureon-ai.tech.evil.com", "https://aureon-ai.tech"])
def test_build_check_rejects_hosts_outside_connect_src(url: str) -> None:
    assert _run(url).returncode == 1


def test_build_check_fails_when_csp_and_backend_diverge(tmp_path: Path) -> None:
    csp = tmp_path / "csp.conf"
    csp.write_text(CSP_FILE.read_text().replace("api.aureon-ai.tech", "api.other.tech"))
    assert _run("https://api.aureon-ai.tech", csp).returncode == 1
    assert _run("https://api.other.tech", csp).returncode == 0


def test_build_script_runs_the_check_and_default_backend_is_allowed() -> None:
    script = (ROOT / "scripts/build-web-app.sh").read_text()
    assert "check-web-backend-csp.sh" in script
    default = re.search(r'BACKEND_URL="\$\{BACKEND_URL:-([^}]*)\}"', script).group(1)
    assert _run(default).returncode == 0
