"""web.aureon-ai.tech forwards to aura.aureon-ai.tech once the move is switched on, and not before.

Plan: docs/plans/aura-new-addresses_plan.md, stage 4. The two settings of the move are empty in the
image, so a deploy changes nothing by itself. These run the real nginx where there is one.
"""
from __future__ import annotations

import http.client
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[3]
NGINX = ROOT / "aura_web/nginx"
TEMPLATE = (NGINX / "default.conf.template").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "aura_web/Dockerfile").read_text(encoding="utf-8")

OLD, NEW = "web.aureon-ai.tech", "aura.aureon-ai.tech"
FORWARD = f"https://{NEW}"
PAGE = "https://aureon-ai.tech/projects/aura"
FILES = {
    "app/index.html": "app", "app/main.dart.js": "code", "app/app-version.json": "{}", "app/assets/a.bin": "asset",
    "web/index.html": "web", "us/index.html": "us", "plans/index.html": "plans", "desktop-ide/install.html": "install",
    "desktop-ide/download/latest.json": "{}", "desktop-ide/download/AURA-Desktop-Setup.cmd": "cmd",
    "desktop-ide/download/aura-desktop-windows-x64-setup.exe": "exe", "404.html": "none",
}


def test_the_move_is_off_in_the_image() -> None:
    assert re.search(r"^ENV AURA_FORWARD_TO= AURA_PAGE_URL=$", DOCKERFILE, re.M)


class Site:
    def __init__(self, port: int) -> None:
        self.port = port

    def get(self, path: str, host: str = OLD) -> tuple[int, str | None]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request("GET", path, headers={"Host": host})
        response = connection.getresponse()
        response.read()
        connection.close()
        return response.status, response.getheader("Location")


def _serve(tmp_path: Path, forward: str, page: str) -> Iterator[Site]:
    if shutil.which("nginx") is None:
        pytest.skip("no nginx binary here")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    for name, text in FILES.items():
        file = tmp_path / "html" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    for folder in ("snippets", "logs"):
        (tmp_path / folder).mkdir()
    for snippet in NGINX.glob("security-headers*.conf"):
        shutil.copy(snippet, tmp_path / "snippets" / snippet.name)
    rendered = TEMPLATE
    for old, new in (("${PORT}", f"127.0.0.1:{port}"), ("${AURA_FORWARD_TO}", forward), ("${AURA_PAGE_URL}", page),
                     ("/etc/nginx/snippets", f"{tmp_path}/snippets"), ("/usr/share/nginx/html", f"{tmp_path}/html"),
                     ("/var/log/nginx/access.log", f"{tmp_path}/logs/access.log")):
        rendered = rendered.replace(old, new)
    (tmp_path / "site.conf").write_text("\n".join(x for x in rendered.splitlines() if "listen [::]" not in x))
    temp = " ".join(f"{d}_temp_path {tmp_path}/{d};" for d in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    (tmp_path / "nginx.conf").write_text(
        f"daemon off; master_process off; pid {tmp_path}/n.pid; error_log {tmp_path}/logs/error.log; events {{}}\n"
        f"http {{ {temp} include {tmp_path}/site.conf; }}\n")
    process = subprocess.Popen(["nginx", "-c", str(tmp_path / "nginx.conf")], stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(100):
            if process.poll() is not None:
                pytest.fail(process.stderr.read())
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)
        yield Site(port)
    finally:
        process.terminate()
        process.wait(10)


@pytest.fixture
def before(tmp_path: Path) -> Iterator[Site]:
    yield from _serve(tmp_path, "", "")


@pytest.fixture
def after(tmp_path: Path) -> Iterator[Site]:
    yield from _serve(tmp_path, FORWARD, PAGE)


def test_nothing_is_forwarded_before_the_move(before: Site) -> None:
    for path in ("/app/", "/app/invite?token=t", "/web/", "/us", "/plans", "/desktop-ide/install"):
        assert before.get(path) == (200, None), path
    assert before.get("/") == (302, "/app/")
    assert before.get("/", NEW) == (302, "/web/")


@pytest.mark.parametrize("path,place", [
    ("/", "/web/"), ("/app", "/web/"), ("/app/", "/web/"), ("/app/index.html", "/web/"), ("/web/", "/web/"),
    ("/app/?source=pwa", "/web/?source=pwa"),
    ("/app/invite?token=a%2Bb&x=1", "/web/invite?token=a%2Bb&x=1"),
    ("/app/desktop-sign-in?state=s&port=1", "/web/desktop-sign-in?state=s&port=1"),
    ("/plans", "/plans"), ("/plans/", "/plans"), ("/us", "/us"), ("/android", "/android"),
    ("/desktop-ide", "/desktop-ide/install"), ("/desktop-ide/", "/desktop-ide/install"),
    ("/desktop-ide/install", "/desktop-ide/install"), ("/desktop-ide/install/", "/desktop-ide/install"),
])
def test_pages_go_to_their_new_place(after: Site, path: str, place: str) -> None:
    assert after.get(path) == (302, FORWARD + place)


@pytest.mark.parametrize("path", [
    "/healthz", "/app/main.dart.js", "/app/app-version.json", "/app/assets/a.bin", "/desktop-ide/download/latest.json",
    "/desktop-ide/download/AURA-Desktop-Setup.cmd", "/desktop-ide/download/aura-desktop-windows-x64-setup.exe",
])
def test_files_stay_for_open_tabs_and_old_installers(after: Site, path: str) -> None:
    assert after.get(path) == (200, None)


def test_an_unknown_page_is_still_not_found(after: Site) -> None:
    assert after.get("/nothing-here") == (404, None)
    assert after.get("//evil.example/app/")[1] is None


def test_the_new_address_and_the_health_check_are_never_forwarded(after: Site) -> None:
    for host in (NEW, "healthcheck.railway.app", "aura-web-production.up.railway.app"):
        assert after.get("/app/", host) == (200, None), host
        assert after.get("/us", host) == (200, None), host


def test_the_new_front_door_is_auras_page_on_the_company_site(after: Site) -> None:
    assert after.get("/", NEW) == (302, PAGE)
    assert after.get("/", "aura-web-production.up.railway.app") == (302, "/app/")
