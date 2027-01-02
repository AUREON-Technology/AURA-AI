"""nginx lets a full-size project attachment reach the gateway (audit INT-001).

`POST /api/v3/agents/tasks/attachments` accepts a file up to `AgentTaskSettings.attachment_max_bytes`
(25 MB by default) plus the multipart envelope, but both VPS server blocks cap request bodies at 20m,
so nginx answered 413 to a 20-25 MB file the gateway would have taken. Each block now has an
exact-match location for that one route with a larger cap, and otherwise proxies exactly as its
general `/api/` location does: the larger cap must not come with a different upstream, rate limit or
timeout. Same shape as `test_nginx_voice_upload_size.py`.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_TEMPLATE = _ROOT / "deploy" / "nginx" / "templates" / "aura.conf.template"
_HOST_PROXY = _ROOT / "deploy" / "nginx" / "host-proxy.conf.example"
_ENVELOPE = 1024 * 1024
_ROUTE = "/api/v3/agents/tasks/attachments"
#: Chat and Library uploads (ADR-096): their routes carry a chat's id, hence the pattern.
_FILES = "~ ^/api/v3/(knowledge/documents/upload|chats/[^/]+/files)$"


def _blocks(text: str, header: str) -> list[str]:
    blocks = []
    for match in re.finditer(re.escape(header) + r" \{", text):
        depth, i = 0, match.end() - 1
        while True:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            if depth == 0:
                break
            i += 1
        blocks.append(text[match.end():i])
    return blocks


def _directives(block: str) -> list[str]:
    lines = [line.split("#", 1)[0].strip() for line in block.splitlines()]
    return sorted(line for line in lines if line and not line.startswith("client_max_body_size"))


def _default_limit_bytes(location: str) -> int:
    from aura_core.config.settings import AgentTaskSettings, ChatFilesSettings, KnowledgeSettings

    if location == _FILES:
        return max(ChatFilesSettings().max_file_bytes, KnowledgeSettings().upload_bytes)
    return AgentTaskSettings().attachment_max_bytes


def _cap_bytes(block: str) -> int:
    caps = re.findall(r"client_max_body_size\s+(\d+)m;", block)
    assert len(caps) == 1, "the attachments location must set its own body cap"
    return int(caps[0]) * 1024 * 1024


@pytest.mark.parametrize("location", [f"= {_ROUTE}", _FILES], ids=["projects", "chat and Library"])
@pytest.mark.parametrize(("path", "count", "twin"), [
    (_TEMPLATE, 2, "location /api/"),
    (_HOST_PROXY, 1, "location /"),
])
def test_every_server_block_lets_a_full_size_attachment_through(path: Path, count: int, twin: str, location: str) -> None:
    text = path.read_text(encoding="utf-8")
    attachments = _blocks(text, f"location {location}")
    # The HTTPS server blocks are the last ones; host-proxy also has a port-80 `location /`.
    general = _blocks(text, twin)[-count:]
    assert len(attachments) == count, f"{path.name}: expected {count} attachment locations"
    assert len(general) == count, f"{path.name}: no `{twin}` to compare with"
    needed = _default_limit_bytes(location) + _ENVELOPE
    for block, base in zip(attachments, general):
        assert _cap_bytes(block) >= needed, f"{path.name}: cap below {math.ceil(needed / 2**20)} MiB"
        assert _directives(block) == _directives(base), (
            f"{path.name}: the attachments location must proxy exactly like `{twin}`"
        )


def test_the_server_default_stays_at_the_document_ceiling() -> None:
    """Only the routes that take files (and the voice ones) are widened; every other body keeps the 20m server cap."""
    for path in (_TEMPLATE, _HOST_PROXY):
        server_level = re.findall(r"^    client_max_body_size\s+(\d+)m;", path.read_text(encoding="utf-8"), re.M)
        assert server_level and set(server_level) == {"20"}, (path.name, server_level)
