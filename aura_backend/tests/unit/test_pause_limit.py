"""A pause must end before anything waiting on the paused turn gives up (AG-026).

The pause holds the turn silently. The proxy in front of the gateway cuts a connection that
carries no bytes for ``proxy_read_timeout``, and a background task is cut off after
``task_timeout_s`` -- pause time included, because nothing stops that clock. A pause longer than
either is not a pause but a way to lose the turn.
"""

from __future__ import annotations

import re
from pathlib import Path

from aura_core.config.settings import AgentTaskSettings
from aura_core.kernel.active_turns import MAX_PAUSE_S

NGINX = Path(__file__).resolve().parents[3] / "deploy" / "nginx" / "templates" / "aura.conf.template"


def _read_timeout(location: str) -> float:
    text = NGINX.read_text(encoding="utf-8")
    block = re.search(re.escape(location) + r"\s*\{(.*?)\n    \}", text, re.S)
    assert block, f"no {location} block in the nginx template"
    seconds = re.search(r"proxy_read_timeout\s+(\d+)s", block.group(1))
    assert seconds, f"{location} has no proxy_read_timeout"
    return float(seconds.group(1))


def test_a_pause_ends_before_the_proxy_gives_up_on_a_silent_chat_turn() -> None:
    assert MAX_PAUSE_S < _read_timeout("location = /api/v3/chat")


def test_a_pause_ends_before_the_proxy_gives_up_on_a_silent_stream() -> None:
    assert MAX_PAUSE_S < _read_timeout("location /api/v3/chat/stream")


def test_a_pause_leaves_a_task_most_of_its_time() -> None:
    assert MAX_PAUSE_S <= AgentTaskSettings().task_timeout_s / 2
