"""``TurnRunLog`` over the ``Cache`` port (ADR-072 WP-02).

Works on the in-memory cache (one process) and on Redis (every worker), with no new
infrastructure. Key layout, prefix ``aura:turnrun:v1:``::

    {run}:seq              counter (incr)                      -> the next frame's sequence number
    {run}:frames           capped list (append_capped)          -> ``<seq>:<payload>`` items
    {run}:meta             JSON                                 -> owner, session, status, timestamps
    session:{key}:claim    counter (incr)                       -> one running run per session
    session:{key}:owner    the run id holding the claim
    session:{key}:runs     capped list of the run ids opened for the session (so retention can find them)

A frame's payload (``{seq, at, type, data}`` as JSON) is encrypted with the field cipher when one
is enabled -- frames carry code and command output. The sequence number stays in clear in front of
the payload so a follower skips old frames without decrypting them. Every key has a TTL.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from ..domain.turn_runs import TERMINAL_STATUSES, RunFrame, RunMeta
from ..ports.storage import Cache

__all__ = ["CacheTurnRunLog"]

_P = "aura:turnrun:v1:"
#: Run ids remembered per session for :meth:`purge_session`. Older runs are long past their TTL.
_MAX_INDEXED_RUNS = 200


class CacheTurnRunLog:
    def __init__(
        self,
        cache: Cache,
        *,
        clock: Callable[[], datetime],
        cipher: Any = None,
        max_frames: int = 5000,
        log_ttl_s: int = 172_800,
    ) -> None:
        self._cache = cache
        self._clock = clock
        self._cipher = cipher if cipher is not None and getattr(cipher, "enabled", False) else None
        self._max_frames = max_frames
        self._ttl = log_ttl_s

    # -- keys ----------------------------------------------------------------------------------

    @staticmethod
    def _k(run_id: str, part: str) -> str:
        return f"{_P}{run_id}:{part}"

    @staticmethod
    def _sk(session_key: str, part: str) -> str:
        return f"{_P}session:{session_key}:{part}"

    # -- meta ----------------------------------------------------------------------------------

    async def _load(self, run_id: str) -> dict[str, Any] | None:
        raw = await self._cache.get(self._k(run_id, "meta"))
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    async def _save(self, run_id: str, doc: Mapping[str, Any]) -> None:
        await self._cache.set(self._k(run_id, "meta"), json.dumps(doc).encode(), ttl_s=self._ttl)

    async def _meta_from(self, doc: Mapping[str, Any], items: list[bytes] | None = None) -> RunMeta:
        run_id = doc["run_id"]
        if items is None:
            items = await self._cache.get_list(self._k(run_id, "frames"))
        raw_seq = await self._cache.get(self._k(run_id, "seq"))
        last = int(raw_seq) if raw_seq else 0
        first = self._seq_of(items[0]) if items else 1
        return RunMeta(
            run_id=run_id, owner_id=doc["owner_id"], session_key=doc.get("session_key"), status=doc["status"],
            created_at=datetime.fromisoformat(doc["created_at"]),
            updated_at=datetime.fromisoformat(doc["updated_at"]),
            last_seq=last, first_seq=first,
        )

    @staticmethod
    def _seq_of(item: bytes) -> int:
        return int(item.split(b":", 1)[0])

    async def open(self, run_id: str, owner_id: str, session_key: str | None) -> RunMeta:
        now = self._clock().isoformat()
        doc = {"run_id": run_id, "owner_id": owner_id, "session_key": session_key, "status": "running",
               "created_at": now, "updated_at": now}
        await self._save(run_id, doc)
        if session_key is not None:
            await self._cache.append_capped(
                self._sk(session_key, "runs"), run_id.encode(), max_len=_MAX_INDEXED_RUNS, ttl_s=self._ttl)
        return await self._meta_from(doc, [])

    async def meta(self, run_id: str) -> RunMeta | None:
        doc = await self._load(run_id)
        return None if doc is None else await self._meta_from(doc)

    async def touch(self, run_id: str) -> None:
        doc = await self._load(run_id)
        if doc is None or doc["status"] != "running":
            return
        doc["updated_at"] = self._clock().isoformat()
        await self._save(run_id, doc)
        # Keep the frame list and counter alive as long as the run is.
        await self._cache.incr(self._k(run_id, "seq"), ttl_s=self._ttl, amount=0)

    async def finish(self, run_id: str, status: str) -> RunMeta:
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"not a terminal run status: {status}")
        doc = await self._load(run_id)
        if doc is None:
            raise KeyError(run_id)
        if doc["status"] == "running":
            doc["status"] = status
            doc["updated_at"] = self._clock().isoformat()
            await self._save(run_id, doc)
        return await self._meta_from(doc)

    # -- frames --------------------------------------------------------------------------------

    async def append(self, run_id: str, frame_type: str, data: Mapping[str, object]) -> int:
        seq = await self._cache.incr(self._k(run_id, "seq"), ttl_s=self._ttl)
        body = json.dumps(
            {"seq": seq, "at": self._clock().isoformat(), "type": frame_type, "data": dict(data)}, default=str)
        if self._cipher is not None:
            body = self._cipher.encrypt(body, context=run_id)
        item = f"{seq}:{body}".encode("utf-8")
        await self._cache.append_capped(self._k(run_id, "frames"), item, max_len=self._max_frames, ttl_s=self._ttl)
        return seq

    def _decode(self, run_id: str, item: bytes) -> RunFrame:
        body = item.split(b":", 1)[1].decode("utf-8")
        if self._cipher is not None:
            body = self._cipher.decrypt(body, context=run_id)
        doc = json.loads(body)
        return RunFrame(seq=int(doc["seq"]), at=datetime.fromisoformat(doc["at"]), type=doc["type"],
                        data=doc["data"])

    async def read(self, run_id: str, *, after: int = 0, limit: int = 500) -> tuple[RunMeta, list[RunFrame], bool]:
        doc = await self._load(run_id)
        if doc is None:
            raise KeyError(run_id)
        items = await self._cache.get_list(self._k(run_id, "frames"))
        meta = await self._meta_from(doc, items)
        newer = [i for i in items if self._seq_of(i) > after][: max(0, limit)]
        frames = [self._decode(run_id, i) for i in newer]
        gap = bool(items) and after + 1 < meta.first_seq
        return meta, frames, gap

    # -- one running run per session -----------------------------------------------------------

    async def claim_session(self, session_key: str, run_id: str, *, ttl_s: int) -> bool:
        owner_key = self._sk(session_key, "owner")
        # A plain read first: a refused claim must not extend the holder's life.
        if await self._cache.get(owner_key) is not None:
            return False
        if await self._cache.incr(self._sk(session_key, "claim"), ttl_s=ttl_s) != 1:
            return False
        await self._cache.set(owner_key, run_id.encode(), ttl_s=ttl_s)
        return True

    async def release_session(self, session_key: str, run_id: str) -> None:
        owner_key = self._sk(session_key, "owner")
        holder = await self._cache.get(owner_key)
        if holder is None or holder.decode() != run_id:
            return
        await self._cache.delete(owner_key)
        await self._cache.delete(self._sk(session_key, "claim"))

    async def session_holder(self, session_key: str) -> str | None:
        """The run id currently holding the session, if any (for the 409 body)."""
        raw = await self._cache.get(self._sk(session_key, "owner"))
        return None if raw is None else raw.decode()

    # -- deletion (retention and erasure) ------------------------------------------------------

    async def purge_session(self, owner_id: str, session_id: str) -> int:
        """Delete every run logged for the owner's session: frames, counter, record and the claim.

        Returns how many runs were removed. Raises when a run is still readable afterwards (the
        cache swallows its own delete errors), so the caller reports it instead of assuming. Runs
        started before the index existed are not found; they expire with their TTL. A run whose
        record names another owner is left alone, whatever the index says."""
        key = f"{owner_id}:{session_id}"
        index = self._sk(key, "runs")
        run_ids = [raw.decode() for raw in await self._cache.get_list(index)]
        removed = 0
        for run_id in dict.fromkeys(run_ids):
            doc = await self._load(run_id)
            if doc is not None and doc.get("owner_id") != owner_id:
                continue
            for part in ("meta", "seq", "frames"):
                await self._cache.delete(self._k(run_id, part))
            if await self._cache.get(self._k(run_id, "meta")) is not None \
                    or await self._cache.get_list(self._k(run_id, "frames")):
                raise RuntimeError(f"run {run_id} could not be deleted")
            removed += 1
        await self._cache.delete(self._sk(key, "owner"))
        await self._cache.delete(self._sk(key, "claim"))
        await self._cache.delete(index)
        return removed
