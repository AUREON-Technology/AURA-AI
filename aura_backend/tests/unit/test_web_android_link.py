"""The website's Android install link (web.aureon-ai.tech/android, aura_web/nginx).

One address sends a visitor to the newest APK released on GitHub. The web app and the policies and
contact page (/us) both link to it, so neither names a version. A visitor must never land on
GitHub's error page: when the file is missing they go to /us, which says so; when GitHub cannot be
asked they are sent to the file anyway. The routing tests run a real nginx against a stand-in for
GitHub, where an nginx binary is available (the CI runner has one).
"""
from __future__ import annotations

import contextlib
import http.client
import re
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
NGINX_DIR = ROOT / "aura_web" / "nginx"
TEMPLATE = (NGINX_DIR / "default.conf.template").read_text(encoding="utf-8")
US_HTML = (ROOT / "aura_web" / "site" / "us" / "index.html").read_text(encoding="utf-8")
US_CSS = (ROOT / "aura_web" / "site" / "us" / "assets" / "us.css").read_text(encoding="utf-8")
APK = "https://github.com/AUREON-Technology/AURA-AI/releases/download/channel-stable/aura-android.apk"

needs_nginx = pytest.mark.skipif(shutil.which("nginx") is None, reason="no nginx binary here")


def test_the_link_is_the_file_every_phone_release_replaces() -> None:
    assert TEMPLATE.count(APK) == 1
    script = (ROOT / "scripts" / "deploy_app_lib.ps1").read_text(encoding="utf-8-sig")
    assert "$script:AuraRepo = 'AUREON-Technology/AURA-AI'" in script
    assert "'release', 'upload', 'channel-stable'" in script
    assert "'aura-android.apk'" in script


def test_the_us_page_offers_it_without_a_script() -> None:
    assert re.search(r'<a class="btn" href="/android" rel="nofollow">', US_HTML)
    assert "Install the Android app" in US_HTML
    # Hidden until /android sends someone to it, by address alone.
    assert re.search(r'<p class="platform-note" id="android-unavailable" hidden>', US_HTML)
    assert "#android-unavailable:target { display: block;" in US_CSS
    assert "return 302 /us#android-unavailable;" in TEMPLATE


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def _github(status: int) -> Iterator[tuple[str, list[tuple[str, dict[str, str]]]]]:
    """A stand-in for GitHub's download address that answers every request with ``status``."""
    seen: list[tuple[str, dict[str, str]]] = []

    class Handler(BaseHTTPRequestHandler):
        def _answer(self) -> None:
            seen.append((self.command, {k.lower(): v for k, v in self.headers.items()}))
            self.send_response(status)
            if status in (301, 302):
                self.send_header("Location", "https://signed.example/one-visitor-only")
            self.send_header("Set-Cookie", "gh=1")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_HEAD = _answer

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/aura-android.apk", seen
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def _site(tmp_path: Path, apk: str) -> Iterator[int]:
    """The real site config on a free port, with ``apk`` in place of the GitHub address."""
    port = _free_port()
    (tmp_path / "snippets").mkdir()
    for snippet in NGINX_DIR.glob("security-headers*.conf"):
        (tmp_path / "snippets" / snippet.name).write_text(snippet.read_text(encoding="utf-8"))
    (tmp_path / "logs").mkdir()
    shutil.copytree(ROOT / "aura_web" / "site", tmp_path / "html")
    rendered = (
        TEMPLATE.replace("${PORT}", f"127.0.0.1:{port}").replace("${AURA_FORWARD_TO}", "").replace("${AURA_PAGE_URL}", "")
        .replace(APK, apk)
        .replace("/etc/nginx/snippets", str(tmp_path / "snippets"))
        .replace("/var/log/nginx/access.log", str(tmp_path / "logs" / "access.log"))
        .replace("/usr/share/nginx/html", str(tmp_path / "html"))
    )
    rendered = "\n".join(line for line in rendered.splitlines() if "listen [::]" not in line)
    (tmp_path / "default.conf").write_text(rendered)
    conf = tmp_path / "nginx.conf"
    conf.write_text(
        f"daemon off; pid {tmp_path}/n.pid; error_log {tmp_path}/logs/error.log; events {{}}\n"
        "http { include /etc/nginx/mime.types; "
        + " ".join(f"{d}_temp_path {tmp_path}/{d};" for d in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
        + f" include {tmp_path}/default.conf; }}\n"
    )
    process = subprocess.Popen(["nginx", "-c", str(conf)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise AssertionError(process.stdout.read().decode() if process.stdout else "nginx stopped")
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
                break
            time.sleep(0.05)
        yield port
    finally:
        process.terminate()
        process.wait(timeout=10)


def _get(port: int, path: str) -> http.client.HTTPResponse:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    connection.request("GET", path, headers={"Cookie": "a=b", "X-Forwarded-For": "203.0.113.9"})
    response = connection.getresponse()
    response.read()
    connection.close()
    return response


@needs_nginx
def test_a_released_app_is_downloaded_from_github(tmp_path: Path) -> None:
    with _github(302) as (apk, seen), _site(tmp_path, apk) as port:
        answer = _get(port, "/android")
        assert answer.status == 302
        assert answer.getheader("Location") == apk, "the lasting address, not GitHub's one-time one"
        assert answer.getheader("Cache-Control") == "no-store"
        assert answer.getheader("Set-Cookie") is None
        assert answer.getheader("X-Content-Type-Options") == "nosniff"
        assert _get(port, "/android/").getheader("Location") == "/android"
    [(method, headers)] = seen
    assert method == "HEAD", "the 70 MB file must not pass through this service"
    assert "cookie" not in headers and "x-forwarded-for" not in headers


@needs_nginx
def test_with_no_release_the_visitor_is_told_on_our_own_page(tmp_path: Path) -> None:
    with _github(404) as (apk, _), _site(tmp_path, apk) as port:
        answer = _get(port, "/android")
        assert (answer.status, answer.getheader("Location")) == (302, "/us#android-unavailable")
        assert answer.getheader("Cache-Control") == "no-store"
        assert _get(port, "/us").status == 200


@needs_nginx
@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_failed_check_never_blocks_the_download(tmp_path: Path, status: int) -> None:
    with _github(status) as (apk, _), _site(tmp_path, apk) as port:
        answer = _get(port, "/android")
        assert (answer.status, answer.getheader("Location")) == (302, apk)


@needs_nginx
def test_github_out_of_reach_never_blocks_the_download(tmp_path: Path) -> None:
    apk = f"http://127.0.0.1:{_free_port()}/aura-android.apk"
    with _site(tmp_path, apk) as port:
        answer = _get(port, "/android")
        assert (answer.status, answer.getheader("Location")) == (302, apk)
