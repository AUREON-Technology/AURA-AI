"""The web service's access log must not carry a query string (audit W-19).

``/app/invite?token=...`` holds a single-use invite token. nginx's default ``main`` log format
writes ``$request`` (query included) and ``$http_referer`` (the same URL on every asset the page then
loads), so both would put the token into the container's stdout, which Railway keeps. The service
logs the path only, server-wide. ``nginx -t`` runs when an nginx binary is available; the image's own
build runs it too (``aura_web/Dockerfile``).
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

NGINX_DIR = Path(__file__).resolve().parents[3] / "aura_web" / "nginx"
TEMPLATE = NGINX_DIR / "default.conf.template"


def _text() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def _log_format() -> str:
    match = re.search(r"log_format\s+aura_noquery\s+(.*?);", _text(), re.S)
    assert match, "default.conf.template must define the aura_noquery log format"
    return match.group(1)


def test_the_log_format_logs_the_path_not_the_request_line() -> None:
    fmt = _log_format()
    assert "$uri" in fmt
    for leaky in ("$request ", "$request\"", "$request_uri", "$args", "$query_string", "$http_referer"):
        assert leaky not in fmt, f"{leaky!r} would put the query string in the log"
    assert "$request_method" in fmt  # the verb alone is fine


def test_the_referrer_is_logged_without_its_query() -> None:
    text = _text()
    assert re.search(r'map\s+\$http_referer\s+\$aura_referer_path\s*\{[^}]*"~\^\(\[\^\?#\]\*\)"\s+\$1;', text, re.S)
    assert "$aura_referer_path" in _log_format()


def test_the_server_uses_it_and_only_healthz_turns_logging_off() -> None:
    text = _text()
    server = text[text.index("server {"):]
    assert re.search(r"access_log\s+/var/log/nginx/access\.log\s+aura_noquery;", server)
    assert server.count("access_log off;") == 1
    healthz = server[server.index("location = /healthz"):]
    assert "access_log off;" in healthz.split("}")[0]


@pytest.mark.skipif(shutil.which("nginx") is None, reason="no nginx binary here")
def test_nginx_accepts_the_rendered_config(tmp_path: Path) -> None:
    (tmp_path / "snippets").mkdir()
    for snippet in NGINX_DIR.glob("security-headers*.conf"):
        (tmp_path / "snippets" / snippet.name).write_text(snippet.read_text(encoding="utf-8"))
    (tmp_path / "html").mkdir()
    (tmp_path / "logs").mkdir()
    rendered = (
        _text()
        .replace("${PORT}", "8089")
        .replace("${AURA_FORWARD_TO}", "")
        .replace("${AURA_PAGE_URL}", "")
        .replace("/etc/nginx/snippets", str(tmp_path / "snippets"))
        .replace("/var/log/nginx/access.log", str(tmp_path / "logs" / "access.log"))
        .replace("/usr/share/nginx/html", str(tmp_path / "html"))
    )
    # This sandbox-style check has no IPv6; the production listener is checked by the image build.
    rendered = "\n".join(line for line in rendered.splitlines() if "listen [::]" not in line)
    (tmp_path / "default.conf").write_text(rendered)
    conf = tmp_path / "nginx.conf"
    conf.write_text(
        f"pid {tmp_path}/n.pid; error_log {tmp_path}/logs/error.log; events {{}}\n"
        f"http {{ include {shutil.which('nginx') and '/etc/nginx/mime.types'}; "
        + " ".join(f"{d}_temp_path {tmp_path}/{d};" for d in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
        + f" include {tmp_path}/default.conf; }}\n"
    )
    result = subprocess.run(["nginx", "-t", "-c", str(conf)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
