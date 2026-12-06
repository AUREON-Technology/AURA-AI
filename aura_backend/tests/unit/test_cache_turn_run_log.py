"""CacheTurnRunLog: the run log over the Cache port (ADR-072 WP-02)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from aura_core.adapters.cache_turn_run_log import CacheTurnRunLog
from aura_core.adapters.field_crypto import FieldCipher
from aura_core.llm.cache import InMemoryCache

SECRET = "ZEBRA-TOKEN-7731"


def _log(clock, cache=None, **kw):
    cache = cache if cache is not None else InMemoryCache(max_entries=10_000)
    return CacheTurnRunLog(cache, clock=clock.now, **kw), cache


@pytest.mark.asyncio
async def test_append_assigns_increasing_seq_from_one(clock):
    log, _ = _log(clock)
    await log.open("r1", "alice", "s1")
    assert [await log.append("r1", "token", {"text": c}) for c in "abc"] == [1, 2, 3]
    meta = await log.meta("r1")
    assert (meta.last_seq, meta.first_seq, meta.status) == (3, 1, "running")


@pytest.mark.asyncio
async def test_read_after_returns_only_newer_frames_in_order(clock):
    log, _ = _log(clock)
    await log.open("r1", "alice", None)
    for c in "abcd":
        await log.append("r1", "token", {"text": c})
    _, frames, gap = await log.read("r1", after=2)
    assert [f.seq for f in frames] == [3, 4]
    assert [f.data["text"] for f in frames] == ["c", "d"]
    assert gap is False
    _, limited, _ = await log.read("r1", after=0, limit=2)
    assert [f.seq for f in limited] == [1, 2]


@pytest.mark.asyncio
async def test_finish_is_idempotent_first_terminal_status_wins(clock):
    log, _ = _log(clock)
    await log.open("r1", "alice", None)
    assert (await log.finish("r1", "done")).status == "done"
    assert (await log.finish("r1", "failed")).status == "done"
    assert (await log.meta("r1")).status == "done"


@pytest.mark.asyncio
async def test_gap_reported_when_cap_dropped_frames(clock):
    log, _ = _log(clock, max_frames=3)
    await log.open("r1", "alice", None)
    for i in range(5):
        await log.append("r1", "token", {"text": str(i)})
    meta, frames, gap = await log.read("r1", after=0)
    assert gap is True
    assert [f.seq for f in frames] == [3, 4, 5]
    assert meta.first_seq == 3 and meta.last_seq == 5
    _, _, gap_ok = await log.read("r1", after=2)
    assert gap_ok is False


@pytest.mark.asyncio
async def test_claim_session_is_exclusive_until_released(clock):
    log, _ = _log(clock)
    assert await log.claim_session("s1", "r1", ttl_s=60) is True
    assert await log.claim_session("s1", "r2", ttl_s=60) is False
    await log.release_session("s1", "r2")  # not the holder: no effect
    assert await log.claim_session("s1", "r3", ttl_s=60) is False
    await log.release_session("s1", "r1")
    assert await log.claim_session("s1", "r2", ttl_s=60) is True


@pytest.mark.asyncio
async def test_touch_refreshes_updated_at(clock):
    log, _ = _log(clock)
    meta = await log.open("r1", "alice", None)
    clock.advance(30)
    await log.touch("r1")
    assert (await log.meta("r1")).updated_at - meta.updated_at == timedelta(seconds=30)


@pytest.mark.asyncio
async def test_missing_run_has_no_meta(clock):
    log, _ = _log(clock)
    assert await log.meta("nope") is None


@pytest.mark.asyncio
async def test_payload_is_not_plaintext_when_cipher_enabled(clock):
    from cryptography.fernet import Fernet

    cipher = FieldCipher([Fernet.generate_key().decode()])
    assert cipher.enabled
    log, cache = _log(clock, cipher=cipher)
    await log.open("r1", "alice", None)
    await log.append("r1", "token", {"text": SECRET})
    raw = b"".join(await cache.get_list("aura:turnrun:v1:r1:frames"))
    assert SECRET.encode() not in raw
    _, frames, _ = await log.read("r1")
    assert frames[0].data["text"] == SECRET
