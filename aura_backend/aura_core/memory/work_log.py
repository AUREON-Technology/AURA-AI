"""What an Engineer session keeps between messages beside the conversation (ADR-089).

Two things, with two lifetimes:

* **The workbench**: the files, command output and results the session has seen, word for word, so the
  next message carries on from them instead of reading everything again. Large, soon out of date, and
  cheap to rebuild, so it lives for a day.
* **Work records**: one short line of facts per finished job -- what was asked, which files changed,
  which commands ran and how they ended. They are taken from the steps themselves, never written by a
  model, and live as long as the conversation.

Both are keyed by owner and session like the conversation (``memory/session.py``), are deleted with it,
and carry the taint of the turns that wrote them (KAN-101).
"""

from __future__ import annotations

import json
import zlib
from dataclasses import dataclass
from typing import Any, Sequence

from ..domain.identifiers import SessionId, UserId
from ..domain.workbench import MaterialEntry, Workbench
from ..observability.logging import get_logger
from ..ports.storage import Cache

__all__ = ["WorkLog", "WorkRecord", "render_records"]

logger = get_logger("memory.work_log")

_BENCH_TTL_S = 24 * 3600
#: The most text one session's workbench may store, before compression. The oldest entries go first.
_MAX_STORED_CHARS = 2_000_000
_MAX_SEEN = 400
_RECORD_CHARS = 900


@dataclass(frozen=True, slots=True)
class WorkRecord:
    text: str
    tainted: bool = False


def render_records(records: Sequence[WorkRecord], *, max_chars: int) -> str:
    """The newest records that fit ``max_chars``, oldest first; empty when there are none."""
    kept: list[str] = []
    left = max_chars
    for record in reversed(records):
        if len(record.text) + 3 > left:
            break
        kept.append(f"- {record.text}")
        left -= len(record.text) + 3
    return "\n".join(reversed(kept))


class WorkLog:
    # Their own namespaces, owner-keyed like the session itself (tests/security/test_idor.py).
    _BENCH = "session-workbench:"
    _RECORDS = "session-work:"

    def __init__(self, cache: Cache, *, ttl_s: int, max_records: int = 20) -> None:
        self._cache = cache
        self._ttl = ttl_s
        self._max_records = max(0, max_records)

    @staticmethod
    def _key(prefix: str, session: SessionId, owner: UserId) -> str:
        return f"{prefix}u{len(owner.value)}:{owner.value}:{session.value}"

    async def _read(self, prefix: str, session: SessionId, owner: UserId) -> dict[str, Any]:
        try:
            raw = await self._cache.get(self._key(prefix, session, owner))
            data = json.loads(zlib.decompress(raw)) if raw else {}
            return data if isinstance(data, dict) else {}
        except Exception:
            # Unreadable means a cold start, as for the conversation itself.
            logger.warning("discarding unreadable session work", exc_info=True)
            return {}

    async def _write(
        self, prefix: str, session: SessionId, owner: UserId, data: dict[str, Any], ttl_s: int
    ) -> None:
        packed = zlib.compress(json.dumps(data, ensure_ascii=False).encode("utf-8"), 6)
        await self._cache.set(self._key(prefix, session, owner), packed, ttl_s=ttl_s)

    # -- the workbench -----------------------------------------------------------------------

    async def open(self, session: SessionId, owner: UserId, bench: Workbench) -> bool:
        """Fill ``bench`` with what the session left on it. Returns whether any of it is tainted."""
        data = await self._read(self._BENCH, session, owner)
        entries = [
            MaterialEntry(str(e[0]), str(e[1]), bench.count(str(e[1])) + 48, str(e[2]))
            for e in data.get("entries", ()) if isinstance(e, list) and len(e) == 3
        ]
        if not entries or not data.get("nonce"):
            return False
        bench.nonce = str(data["nonce"])
        bench.entries[:0] = entries
        bench.seen.update(str(k) for k in data.get("seen", ()))
        return bool(data.get("tainted", True))

    async def save(
        self, session: SessionId, owner: UserId, bench: Workbench, *, tainted: bool,
        clean: Any = None,
    ) -> None:
        """Keep the workbench as the first provider's prompts showed it, so the next message's prompt
        begins with the same bytes. ``clean`` is applied to each text first (stored secrets)."""
        shown = bench.shown()
        kept: list[list[str]] = []
        room = _MAX_STORED_CHARS
        for entry in reversed(shown):
            text = clean(entry.text) if clean is not None else entry.text
            room -= len(text)
            if room < 0:
                break
            kept.append([entry.source, text, entry.path])
        if not kept:
            return
        kept.reverse()
        await self._write(self._BENCH, session, owner, {
            "nonce": bench.nonce, "tainted": bool(tainted), "entries": kept,
            "seen": sorted(bench.seen)[-_MAX_SEEN:],
        }, min(self._ttl, _BENCH_TTL_S))

    # -- finished work -----------------------------------------------------------------------

    async def records(self, session: SessionId, owner: UserId) -> tuple[WorkRecord, ...]:
        if not self._max_records:
            return ()
        data = await self._read(self._RECORDS, session, owner)
        return tuple(
            WorkRecord(str(r[0]), bool(r[1]))
            for r in data.get("records", ()) if isinstance(r, list) and len(r) == 2
        )

    async def record(self, session: SessionId, owner: UserId, record: WorkRecord) -> None:
        if not self._max_records or not record.text.strip():
            return
        text = " ".join(record.text.split())
        text = text if len(text) <= _RECORD_CHARS else f"{text[:_RECORD_CHARS - 4].rstrip()} ..."
        kept = (*await self.records(session, owner), WorkRecord(text, record.tainted))
        await self._write(self._RECORDS, session, owner, {
            "records": [[r.text, r.tainted] for r in kept[-self._max_records:]]
        }, self._ttl)

    async def clear(self, session: SessionId, owner: UserId) -> None:
        for prefix in (self._BENCH, self._RECORDS):
            await self._cache.delete(self._key(prefix, session, owner))
