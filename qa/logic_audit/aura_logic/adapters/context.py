"""Per-call request overrides, set by a solver and read by the adapter.

Inspect's ``ModelAPI.generate`` receives no sample metadata, but context-reasoning cases need
``session_id``, documents-already-ingested ids, ``context`` entries (trusted/untrusted evidence) and
per-turn flags. A solver sets them here; because each Inspect sample runs in its own asyncio task, a
``ContextVar`` cannot leak between concurrent samples.
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any

REQUEST_OVERRIDES: ContextVar[dict[str, Any]] = ContextVar("aura_logic_request_overrides", default={})
USER_ID: ContextVar[str | None] = ContextVar("aura_logic_user", default=None)
