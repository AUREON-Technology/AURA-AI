"""The web app answers at /app/ and /web/ alike, and the CSP allows both names of the API.

Plan: docs/plans/aura-new-addresses_plan.md. One build is served at both paths, so the rules for the
two (headers, caching, dotfiles, invite links) must never drift apart.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
NGINX = ROOT / "aura_web/nginx"
TEMPLATE = (NGINX / "default.conf.template").read_text(encoding="utf-8")
SCRIPT = NGINX / "make-web-path.sh"
CHECK = ROOT / "scripts/check-web-backend-csp.sh"
API_HOSTS = ("api.aureon-ai.tech", "aura-api.aureon-ai.tech")


def _locations(path: str) -> list[str]:
    """Every location of `path`, comments and layout aside, with the path itself written as PATH."""
    text = re.sub(r"^\s*#.*$", "", TEMPLATE, flags=re.M)
    found = re.findall(rf"location (?:[=~]\*? )?\^?/{path}\b[^{{]*\{{[^}}]*\}}", text)
    return [" ".join(block.split()).replace(f"/{path}", "PATH") for block in found]


def test_both_paths_have_the_same_rules() -> None:
    app, web = _locations("app"), _locations("web")
    assert len(app) == 6, app
    assert web == app


def test_front_door_is_app_everywhere_but_auras_own_address() -> None:
    body = re.search(r"map \$host \$aura_front_door \{(.*?)\}", TEMPLATE, re.S).group(1)
    entries = dict(line.strip().rstrip(";").split() for line in body.strip().splitlines())
    assert entries == {"default": "/app/", "aura.aureon-ai.tech": "/web/"}


@pytest.mark.parametrize("name,schemes", [("app", ("https", "wss")), ("plans", ("https",))])
def test_policies_allow_both_names_of_the_api(name: str, schemes: tuple[str, ...]) -> None:
    text = (NGINX / f"security-headers-{name}.conf").read_text(encoding="utf-8")
    sources = re.search(r'Policy "[^"]*connect-src ([^;]*);', text).group(1).split()
    for scheme in schemes:
        for host in API_HOSTS:
            assert f"{scheme}://{host}" in sources


@pytest.mark.parametrize("host", API_HOSTS)
def test_build_check_accepts_both_names_of_the_api(host: str) -> None:
    run = subprocess.run(["bash", str(CHECK), f"https://{host}"], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr


@pytest.mark.parametrize("url", ["https://aura-api.aureon-ai.tech.evil.com", "https://aura-console.aureon-ai.tech"])
def test_build_check_still_rejects_other_hosts(url: str) -> None:
    assert subprocess.run(["bash", str(CHECK), url], capture_output=True).returncode == 1


def _build(root: Path, index: str) -> Path:
    app = root / "app"
    (app / "assets").mkdir(parents=True)
    (app / "index.html").write_text(index)
    (app / "main.dart.js").write_text("app")
    (app / "assets/a.bin").write_text("asset")
    (app / ".last_build_id").write_text("secret-ish")
    shutil.copy(ROOT / "aura_client/web/manifest.json", app / "manifest.json")
    return app


def _run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(SCRIPT), str(root)], capture_output=True, text=True)


def test_script_serves_the_same_build_from_web(tmp_path: Path) -> None:
    app = _build(tmp_path, '<head>\n  <base href="/app/">\n</head>')
    assert _run(tmp_path).returncode == 0
    web = tmp_path / "web"
    assert (web / "index.html").read_text() == '<head>\n  <base href="/web/">\n</head>'
    assert '"id": "/web/"' in (web / "manifest.json").read_text()
    assert (web / "main.dart.js").read_text() == "app"
    assert (web / "assets/a.bin").read_text() == "asset"
    assert os.readlink(web / "assets") == "../app/assets"
    assert not (web / ".last_build_id").exists()
    # The old path is untouched.
    assert '<base href="/app/">' in (app / "index.html").read_text()
    assert '"id": "/app/"' in (app / "manifest.json").read_text()


def test_script_fails_when_a_build_does_not_name_its_base(tmp_path: Path) -> None:
    _build(tmp_path, '<base href="/">')
    run = _run(tmp_path)
    assert run.returncode == 1
    assert "base href" in run.stderr


def test_script_copies_the_not_built_page(tmp_path: Path) -> None:
    (tmp_path / "app").mkdir()
    (tmp_path / "app/index.html").write_text("not built yet")
    assert _run(tmp_path).returncode == 0
    assert (tmp_path / "web/index.html").read_text() == "not built yet"


def test_image_runs_the_script_after_the_app_is_in_place() -> None:
    dockerfile = (ROOT / "aura_web/Dockerfile").read_text(encoding="utf-8")
    fallback = dockerfile.index("cp /tmp/app-missing.html")
    assert fallback < dockerfile.index("sh /tmp/make-web-path.sh /usr/share/nginx/html") < dockerfile.index("nginx -t; \\")
