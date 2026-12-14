"""The public site's shared pieces (aura_web/site): the button, the header, the install page's
download, the 404 page and the web app's stand-in page.

These pin the launch fixes: white text on the button gradient meets WCAG AA (DS-1), the plans
page's call to action is that button (WEB-2), the header row wraps on a phone (WEB-3), the
download stops looking like the main action off Windows or with no build (WEB-6), and the 404 and
"app missing" pages speak to a visitor rather than to whoever deploys the site (WEB-7). Every page
here runs under ``default-src 'none'`` or the app's policy, neither of which allows inline script.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SITE = ROOT / "aura_web" / "site"
CSS = (SITE / "desktop-ide" / "assets" / "install.css").read_text(encoding="utf-8")
INSTALL_HTML = (SITE / "desktop-ide" / "install.html").read_text(encoding="utf-8")
INSTALL_JS = (SITE / "desktop-ide" / "assets" / "install.js").read_text(encoding="utf-8")


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.inline_scripts = 0
        self.inline_styles = 0
        self.style_blocks = 0
        self.handlers = 0
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"] or "")
        if tag == "a" and a.get("href"):
            self.hrefs.append(a["href"] or "")
        if tag == "script" and not a.get("src"):
            self.inline_scripts += 1
        if tag == "style":
            self.style_blocks += 1
        if "style" in a:
            self.inline_styles += 1
        if any(name.startswith("on") for name in a):
            self.handlers += 1


def _parse(path: Path) -> _Page:
    page = _Page()
    page.feed(path.read_text(encoding="utf-8"))
    return page


# --- DS-1: white text on the button gradient ------------------------------------------------


def _luminance(hex_colour: str) -> float:
    def channel(v: float) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _worst_on_white(start: str, end: str, brightness: float = 1.0) -> float:
    a = [int(start[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(end[i:i + 2], 16) for i in (1, 3, 5)]
    worst = 99.0
    for step in range(101):
        t = step / 100
        rgb = [min(255.0, (x + (y - x) * t) * brightness) for x, y in zip(a, b)]
        colour = "#" + "".join(f"{round(v):02x}" for v in rgb)
        worst = min(worst, 1.05 / (_luminance(colour) + 0.05))
    return worst


def test_the_button_gradient_keeps_white_text_at_aa() -> None:
    m = re.search(r"--brand-strong-gradient:\s*linear-gradient\(135deg,\s*(#[0-9a-f]{6}) 0%,\s*(#[0-9a-f]{6}) 100%\)", CSS)
    assert m, "install.css has no --brand-strong-gradient"
    start, end = m.groups()
    hover = re.search(r"\.btn:hover \{ filter: brightness\(([\d.]+)\); \}", CSS)
    assert hover
    assert _worst_on_white(start, end) >= 4.5
    assert _worst_on_white(start, end, float(hover.group(1))) >= 4.5
    btn = re.search(r"\n\.btn \{(.*?)\}", CSS, re.S)
    assert btn and "background: var(--brand-strong-gradient); color: #fff;" in btn.group(1)
    # The old pair, 4.47 and 4.23:1, is behind no white text any more.
    assert "background: var(--brand-gradient)" not in CSS


# --- WEB-2: the plans page's call to action --------------------------------------------------


def test_the_plan_cta_is_the_site_button() -> None:
    script = (SITE / "plans" / "assets" / "plans.js").read_text(encoding="utf-8")
    assert 'el("a", "btn plan-cta",' in script
    assert 'el("a", "tag"' not in script
    assert ".plan-card .plan-cta" in (SITE / "plans" / "assets" / "plans.css").read_text(encoding="utf-8")


# --- WEB-3: the header row wraps ---------------------------------------------------------------


def test_the_header_row_wraps_instead_of_a_fixed_height() -> None:
    # The shared header's rules moved to site-header.css (2026-12-13; test_web_site_header.py).
    header_css = (SITE / "desktop-ide" / "assets" / "site-header.css").read_text(encoding="utf-8")
    row = re.search(r"\.top-row \{([^}]*)\}", header_css)
    links = re.search(r"\.top-links \{([^}]*)\}", header_css)
    assert row and links
    assert "flex-wrap: wrap" in row.group(1) and "min-height: 60px" in row.group(1)
    assert not re.search(r"(^|[\s;])height:", row.group(1))
    assert "flex-wrap: wrap" in links.group(1)


# --- WEB-6: the download off Windows and with no build ---------------------------------------


def test_the_platform_note_sits_above_the_download() -> None:
    assert INSTALL_HTML.index('id="platform-note"') < INSTALL_HTML.index('id="download"')
    assert 'id="download-label"' in INSTALL_HTML
    page = _parse(SITE / "desktop-ide" / "install.html")
    assert page.inline_scripts == 0 and page.handlers == 0 and page.inline_styles == 0


def test_the_script_quiets_the_download_off_windows_and_with_no_build() -> None:
    assert "/^win/i.test(platform)" in INSTALL_JS
    assert "classList.add('btn-secondary')" in INSTALL_JS
    assert "quiet('Download for a Windows PC')" in INSTALL_JS
    # No build (latest.json answers 404): not a link any more, and says so.
    assert "res.status === 404" in INSTALL_JS
    assert "download.removeAttribute('href')" in INSTALL_JS
    assert "setAttribute('aria-disabled', 'true')" in INSTALL_JS
    assert "innerHTML" not in INSTALL_JS
    assert ".btn.btn-secondary {" in CSS and '.btn[aria-disabled="true"]' in CSS


# --- WEB-7: the 404 and "app missing" pages --------------------------------------------------


def test_the_404_page_is_generic_and_links_to_the_main_pages() -> None:
    page = _parse(SITE / "404.html")
    for href in ("/", "/app/", "/plans", "/desktop-ide/install"):
        assert href in page.hrefs, href
    text = (SITE / "404.html").read_text(encoding="utf-8")
    assert "Page not found" in text
    assert page.inline_scripts == 0 and page.handlers == 0
    assert page.inline_styles == 0 and page.style_blocks == 0


def test_the_app_missing_page_is_plain() -> None:
    text = (SITE / "app-missing.html").read_text(encoding="utf-8")
    assert "The web app is being updated. Please try again in a few minutes." in text
    for internal in ("workflow", "built yet", "build", "server"):
        assert internal not in text.lower(), internal
    page = _parse(SITE / "app-missing.html")
    assert page.inline_scripts == 0 and page.handlers == 0
    assert page.inline_styles == 0 and page.style_blocks == 0
