"""The public site's one header (aura_web/site, 2026-12-13): every page shows the same header.

The site is static HTML behind nginx with no include mechanism, so each page carries the header's
markup itself. These tests keep the copies identical: the same logo link, the same links in the
same order, the same shared stylesheet (desktop-ide/assets/site-header.css, served by the existing
/desktop-ide/assets/ location under each page's policy). The one difference allowed is which link
says aria-current="page": the page's own, or none on the 404 page.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SITE = ROOT / "aura_web" / "site"
TEMPLATE = (ROOT / "aura_web" / "nginx" / "default.conf.template").read_text(encoding="utf-8")

# Every HTML page the image serves, with the link its header marks as the current page.
PAGES = {
    "404.html": None,
    "app-missing.html": "/app/",
    "us/index.html": "/us",
    "plans/index.html": "/plans",
    "desktop-ide/install.html": "/desktop-ide/install",
}
LINKS = ["/app/", "/plans", "/desktop-ide/install", "/us"]
STYLESHEET = '<link rel="stylesheet" href="/desktop-ide/assets/site-header.css">'
CURRENT = ' aria-current="page"'


def _html(name: str) -> str:
    return (SITE / name).read_text(encoding="utf-8")


def _header(name: str) -> str:
    m = re.search(r'<header class="top">.*?</header>', _html(name), re.S)
    assert m, f"{name} has no site header"
    return m.group(0)


def test_every_html_page_is_listed() -> None:
    found = {str(path.relative_to(SITE)) for path in SITE.rglob("*.html")}
    assert found == set(PAGES), "a page was added or removed: give it the shared header and list it here"


@pytest.mark.parametrize("name", sorted(PAGES))
def test_the_header_is_the_same_on_every_page(name: str) -> None:
    reference = _header("404.html")
    assert CURRENT not in reference
    assert _header(name).replace(CURRENT, "") == reference
    assert _html(name).count('<header class="top">') == 1


@pytest.mark.parametrize("name", sorted(PAGES))
def test_the_header_marks_only_the_page_itself(name: str) -> None:
    header = _header(name)
    current = re.findall(r'href="([^"]+)"' + CURRENT, header)
    expected = PAGES[name]
    assert current == ([expected] if expected else [])


def test_the_header_holds_the_logo_and_the_four_links() -> None:
    header = _header("404.html")
    assert re.search(r'<a class="brand" href="/" aria-label="AURA AI home">', header)
    nav = re.search(r'<nav class="top-links" aria-label="AURA AI">(.*?)</nav>', header, re.S)
    assert nav
    assert re.findall(r'href="([^"]+)"', nav.group(1)) == LINKS


@pytest.mark.parametrize("name", sorted(PAGES))
def test_every_page_loads_the_shared_stylesheet_after_the_base_one(name: str) -> None:
    html = _html(name)
    base = html.index('<link rel="stylesheet" href="/desktop-ide/assets/install.css">')
    assert html.count(STYLESHEET) == 1 and html.index(STYLESHEET) > base


def test_the_shared_stylesheet_is_served_by_the_assets_location() -> None:
    assert (SITE / "desktop-ide" / "assets" / "site-header.css").is_file()
    assert re.search(r"location /desktop-ide/assets/ \{", TEMPLATE)
    css = (SITE / "desktop-ide" / "assets" / "site-header.css").read_text(encoding="utf-8")
    assert '.top-links a[aria-current="page"]' in css


def test_every_header_link_is_a_page_nginx_serves() -> None:
    # "/" is the front door (a redirect to /app/, or to /web/ on AURA's own address: see
    # test_web_two_addresses.py); the others are the pages themselves.
    assert "location = / { return 302 $aura_front_door; }" in TEMPLATE
    for link in LINKS:
        if link == "/app/":
            assert "location /app/ {" in TEMPLATE
        else:
            assert f"location = {link} {{" in TEMPLATE, link
