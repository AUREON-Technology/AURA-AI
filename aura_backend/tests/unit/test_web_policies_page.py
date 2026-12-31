"""The public policies and contact page, aura.aureon-ai.tech/us (aura_web/site/us/).

The page is what payment providers, the app stores and Egypt's Law 151/2020 expect to find: terms,
privacy, billing, refund and cancellation, acceptable use and cookies, plus the company's contact
details. These tests pin that every policy has its stable anchor (the app's TERMS_URL, PRIVACY_URL
and REFUND_URL point at them), that the contact details are exactly the owner's, that nginx serves
the page under the install page's strict policy, and that the page needs nothing that policy
forbids (no script, no inline style, no third-party origin).
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SITE = ROOT / "aura_web" / "site"
PAGE = SITE / "us" / "index.html"
TEMPLATE = (ROOT / "aura_web" / "nginx" / "default.conf.template").read_text(encoding="utf-8")

SECTIONS = ("contact", "terms", "privacy", "billing", "refund", "acceptable-use", "cookies", "changes")


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.hrefs: list[str] = []
        self.srcs: list[str] = []
        self.scripts = 0
        self.inline_styles = 0
        self.style_blocks = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"] or "")
        if tag in ("a", "link") and a.get("href"):
            self.hrefs.append(a["href"] or "")
        if a.get("src"):
            self.srcs.append(a["src"] or "")
        if tag == "script":
            self.scripts += 1
        if tag == "style":
            self.style_blocks += 1
        if "style" in a:
            self.inline_styles += 1
        if any(name.startswith("on") for name in a):
            self.scripts += 1


@pytest.fixture(scope="module")
def html() -> str:
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def page(html: str) -> _Page:
    parsed = _Page()
    parsed.feed(html)
    return parsed


def test_every_policy_has_its_anchor_and_a_table_of_contents_entry(page: _Page) -> None:
    for section in SECTIONS:
        assert section in page.ids, f"no #{section} section"
        assert f"#{section}" in page.hrefs, f"#{section} is not linked from the page"
    assert len(page.ids) == len(set(page.ids)), "duplicate ids"


def test_every_in_page_link_has_a_target(page: _Page) -> None:
    for href in page.hrefs:
        if href.startswith("#"):
            assert href[1:] in page.ids, f"{href} points nowhere"


def test_contact_details_are_exactly_the_owners(html: str) -> None:
    assert '<span lang="ar" dir="rtl">مصر، الإسكندرية، السيوف شماعة</span>' in html
    assert 'href="tel:+201095953790"' in html
    assert ">+201095953790<" in html
    assert 'href="mailto:anas.ibrahim.gnedy@gmail.com"' in html


def test_the_privacy_policy_names_the_ai_companies(html: str) -> None:
    # The app's onboarding and About texts send people here for the names, so they must be here.
    privacy = html[html.index('<section id="privacy"'):html.index('<section id="billing"')]
    for company in ("Groq", "Anthropic", "OpenRouter", "Cloudflare"):
        assert f"<li><strong>{company}</strong>" in privacy, f"{company} is not listed"
    assert "currently Groq" not in privacy


def test_the_page_needs_nothing_the_strict_policy_forbids(page: _Page) -> None:
    # security-headers.conf: default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'.
    assert page.scripts == 0
    assert page.inline_styles == 0 and page.style_blocks == 0
    for url in page.hrefs + page.srcs:
        if url.startswith(("http://", "https://")):
            # Only <link rel=canonical>-style self references are absolute.
            assert url.startswith("https://aura.aureon-ai.tech/"), url


def test_local_assets_exist(page: _Page) -> None:
    for url in page.hrefs + page.srcs:
        if url.startswith(("/desktop-ide/assets/", "/us/assets/")):
            assert (SITE / url.lstrip("/")).is_file(), f"{url} is not in aura_web/site"


def _location(pattern: str) -> str:
    m = re.search(pattern + r"\s*\{(.*?)\n    \}", TEMPLATE, re.S)
    assert m, f"no nginx location matching {pattern}"
    return m.group(1)


def test_nginx_serves_the_page_under_the_strict_policy() -> None:
    page = _location(r"location = /us")
    assert "try_files /us/index.html =404;" in page
    assert "include /etc/nginx/snippets/security-headers.conf;" in page
    assert "security-headers-app.conf" not in page
    assets = _location(r"location /us/assets/")
    assert "include /etc/nginx/snippets/security-headers.conf;" in assets
    assert re.search(r"location = /us/ \{ return 301 /us; \}", TEMPLATE)


def test_the_us_routes_come_before_the_catch_all_404() -> None:
    assert TEMPLATE.index("location = /us {") < TEMPLATE.index("location / { return 404; }")


def test_the_install_page_links_to_the_policies() -> None:
    install = (SITE / "desktop-ide" / "install.html").read_text(encoding="utf-8")
    assert 'href="/us"' in install
