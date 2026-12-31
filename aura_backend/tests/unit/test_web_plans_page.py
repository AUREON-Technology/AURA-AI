"""The public plans and prices page, aura.aureon-ai.tech/plans (aura_web/site/plans/).

The page lists each plan, its monthly price and its limits. The numbers are not written into the
page: plans.js reads them from ``GET /api/v3/public/plans`` (tests/unit/test_usage_api.py), which
uses the same pricing a checkout charges, so the page cannot drift from billing. These tests pin
that the HTML holds no price of its own, that the script reads that route and writes no HTML, and
that nginx serves the page under the install page's strict policy with exactly one allowance: a
connection to the API the page names.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SITE = ROOT / "aura_web" / "site"
PAGE = SITE / "plans" / "index.html"
SCRIPT = SITE / "plans" / "assets" / "plans.js"
NGINX = ROOT / "aura_web" / "nginx"
TEMPLATE = (NGINX / "default.conf.template").read_text(encoding="utf-8")


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.script_srcs: list[str] = []
        self.inline_scripts = 0
        self.inline_styles = 0
        self.style_blocks = 0
        self.handlers = 0
        self.api: str | None = None
        self._in_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag in ("a", "link") and a.get("href"):
            self.hrefs.append(a["href"] or "")
        if tag == "script":
            if a.get("src"):
                self.script_srcs.append(a["src"] or "")
            else:
                self.inline_scripts += 1
        if tag == "style":
            self.style_blocks += 1
        if "style" in a:
            self.inline_styles += 1
        if any(name.startswith("on") for name in a):
            self.handlers += 1
        if a.get("data-api"):
            self.api = a["data-api"]


@pytest.fixture(scope="module")
def html() -> str:
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def page(html: str) -> _Page:
    parsed = _Page()
    parsed.feed(html)
    return parsed


@pytest.fixture(scope="module")
def script() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def _csp(snippet: str) -> dict[str, str]:
    text = (NGINX / snippet).read_text(encoding="utf-8")
    m = re.search(r'add_header Content-Security-Policy "([^"]+)" always;', text)
    assert m, f"no CSP in {snippet}"
    return {d.split()[0]: " ".join(d.split()[1:]) for d in (p.strip() for p in m.group(1).split(";")) if d}


def test_the_page_holds_no_price_of_its_own(html: str) -> None:
    # A price typed into the HTML would go stale the first time the console changes one.
    assert not re.search(r"EGP\s*\d", html)
    assert not re.search(r"\d+\s*(EGP|piastres|£)", html)


def test_the_script_reads_the_public_plan_list_and_writes_no_html(script: str) -> None:
    assert '"/api/v3/public/plans"' in script
    assert 'credentials: "omit"' in script
    assert "innerHTML" not in script and "outerHTML" not in script and "insertAdjacentHTML" not in script
    assert "document.write" not in script and "eval(" not in script


def test_the_page_needs_only_its_own_script_and_the_api(page: _Page) -> None:
    assert page.inline_scripts == 0 and page.handlers == 0
    assert page.inline_styles == 0 and page.style_blocks == 0
    assert page.script_srcs == ["/plans/assets/plans.js"]
    for url in page.hrefs:
        if url.startswith(("http://", "https://")):
            assert url.startswith("https://aura.aureon-ai.tech/"), url
    assert page.api == "https://aura-api.aureon-ai.tech"


def test_local_assets_exist(page: _Page) -> None:
    for url in page.hrefs + page.script_srcs:
        if url.startswith(("/desktop-ide/assets/", "/us/assets/", "/plans/assets/")):
            assert (SITE / url.lstrip("/")).is_file(), f"{url} is not in aura_web/site"


def test_the_policy_is_the_strict_one_plus_the_api_the_page_names(page: _Page) -> None:
    strict, plans = _csp("security-headers.conf"), _csp("security-headers-plans.conf")
    assert set(plans) == set(strict)
    for directive, value in strict.items():
        if directive != "connect-src":
            assert plans[directive] == value, directive
    # The API the page names, and that server's new name (docs/plans/aura-new-addresses_plan.md).
    assert plans["connect-src"] == f"'self' https://api.aureon-ai.tech {page.api}"
    # The other headers are the strict snippet's, line for line.
    headers = lambda name: sorted(  # noqa: E731
        line for line in (NGINX / name).read_text(encoding="utf-8").splitlines()
        if line.startswith("add_header") and "Content-Security-Policy" not in line
    )
    assert headers("security-headers-plans.conf") == headers("security-headers.conf")


def _location(pattern: str) -> str:
    m = re.search(pattern + r"\s*\{(.*?)\n    \}", TEMPLATE, re.S)
    assert m, f"no nginx location matching {pattern}"
    return m.group(1)


def test_nginx_serves_the_page_and_its_assets_under_the_plans_policy() -> None:
    for block in (_location(r"location = /plans"), _location(r"location /plans/assets/")):
        assert "include /etc/nginx/snippets/security-headers-plans.conf;" in block
        assert "security-headers-app.conf" not in block
    assert "try_files /plans/index.html =404;" in _location(r"location = /plans")
    assert re.search(r"location = /plans/ \{ return 301 /plans; \}", TEMPLATE)
    assert TEMPLATE.index("location = /plans {") < TEMPLATE.index("location / { return 404; }")


def test_the_image_ships_the_plans_policy() -> None:
    dockerfile = (ROOT / "aura_web" / "Dockerfile").read_text(encoding="utf-8")
    assert ("COPY aura_web/nginx/security-headers-plans.conf "
            "/etc/nginx/snippets/security-headers-plans.conf") in dockerfile


def test_the_policies_page_links_to_the_plans_page() -> None:
    us = (SITE / "us" / "index.html").read_text(encoding="utf-8")
    assert us.count('href="/plans"') >= 2
