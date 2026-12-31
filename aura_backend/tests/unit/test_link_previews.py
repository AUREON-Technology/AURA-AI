"""Every page a person can paste into a chat app must carry a link preview (Open Graph).

Without it WhatsApp, Telegram and Slack show a bare hostname and a default title ("Vite + React"
for an untouched template), and the link reads as spam. The surfaces are the Flutter web app (also
what an invite or desktop-sign-in link opens), the desktop install page, and the console (its
layout is checked end to end in aura_admin/tests/e2e/link-preview.spec.ts).

Crawlers read the raw HTML and do not resolve relative urls, so the image must be absolute, and
WhatsApp drops images over roughly 300 KB, so the cards are kept under that.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

# (page, the card image served next to it)
SURFACES = {
    "web app": (ROOT / "aura_client/web/index.html", ROOT / "aura_client/web/og.png"),
    "install page": (
        ROOT / "aura_web/site/desktop-ide/install.html",
        ROOT / "aura_web/site/desktop-ide/assets/og.png",
    ),
}
CONSOLE_IMAGE = ROOT / "aura_admin/public/og.png"


def _meta(html: str, attr: str, key: str) -> str | None:
    tag = re.search(rf'<meta[^>]*{attr}="{re.escape(key)}"[^>]*>', html)
    if not tag:
        return None
    content = re.search(r'content="([^"]*)"', tag.group(0))
    return content.group(1) if content else None


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    return struct.unpack(">II", data[16:24])


@pytest.mark.parametrize("name", SURFACES)
def test_page_has_a_complete_open_graph_card(name: str) -> None:
    html = SURFACES[name][0].read_text(encoding="utf-8")
    for key in ("og:title", "og:description", "og:image", "og:url", "og:site_name"):
        assert _meta(html, "property", key), f"{name}: missing {key}"
    assert _meta(html, "property", "og:type") == "website"
    assert _meta(html, "name", "twitter:card") == "summary_large_image"
    assert _meta(html, "property", "og:image:alt")
    assert "Vite + React" not in html
    # Absolute, https, and the twitter copy points at the same file.
    image = _meta(html, "property", "og:image")
    assert image and image.startswith("https://") and image.endswith("/og.png")
    assert _meta(html, "name", "twitter:image") == image
    assert (_meta(html, "property", "og:image:width"), _meta(html, "property", "og:image:height")) == ("1200", "630")


@pytest.mark.parametrize("name", SURFACES)
def test_card_image_exists_at_the_advertised_path(name: str) -> None:
    page, image_file = SURFACES[name]
    advertised = _meta(page.read_text(encoding="utf-8"), "property", "og:image")
    assert advertised
    assert image_file.name == advertised.rsplit("/", 1)[1]
    assert _png_size(image_file) == (1200, 630)


@pytest.mark.parametrize("image", [s[1] for s in SURFACES.values()] + [CONSOLE_IMAGE])
def test_card_image_is_small_enough_for_whatsapp(image: Path) -> None:
    assert _png_size(image) == (1200, 630)
    assert image.stat().st_size < 300 * 1024


def test_invite_links_do_not_leak_their_token_into_the_card() -> None:
    # /app/invite?token=... serves the same index.html, so og:url must be the static app address.
    html = SURFACES["web app"][0].read_text(encoding="utf-8")
    assert _meta(html, "property", "og:url") == "https://aura.aureon-ai.tech/web/"
    assert "token" not in (_meta(html, "property", "og:url") or "")
