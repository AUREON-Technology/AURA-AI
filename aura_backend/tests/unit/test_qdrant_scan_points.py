"""``QdrantVectorStore.scan_points`` against qdrant-client's own in-process engine (KAN-231).

No server and no network: ``AsyncQdrantClient(location=":memory:")`` runs the real client code
paths (scroll, payload selection, filters) over local storage. It proves the adapter returns the
caller's original ids (not Qdrant's hashed ones), their owner keys, in batches, and nothing else.
"""

from __future__ import annotations

import pytest

pytest.importorskip("qdrant_client")

from aura_core.adapters.qdrant_store import QdrantVectorStore  # noqa: E402
from aura_core.domain.knowledge import IndexIdentity  # noqa: E402
from aura_core.ports.storage import GLOBAL_OWNER, VectorPoint  # noqa: E402

IDENTITY = IndexIdentity("scan_test", 1, "test-model", 4)


@pytest.fixture
async def store():
    from qdrant_client import AsyncQdrantClient

    adapter = QdrantVectorStore("http://unused")
    adapter._client = AsyncQdrantClient(location=":memory:")
    yield adapter
    await adapter._client.close()


def _point(pid: str, owner: str) -> VectorPoint:
    return VectorPoint(pid, [0.1, 0.2, 0.3, 0.4], {"owner_id": owner, "secret_text": "must not be returned"})


async def test_it_returns_original_ids_and_owner_keys_in_batches(store) -> None:
    await store.ensure_index(IDENTITY)
    ids = [f"chunk-{n:03d}" for n in range(25)]
    await store.upsert(IDENTITY, [_point(pid, "alice" if n % 2 else GLOBAL_OWNER) for n, pid in enumerate(ids)])

    batches = [b async for b in store.scan_points(IDENTITY, batch_size=10)]

    assert [len(b) for b in batches] == [10, 10, 5]
    seen = {pid: owner for batch in batches for pid, owner in batch}
    assert set(seen) == set(ids), "the ids the caller gave, not Qdrant's hashed point ids"
    assert seen["chunk-001"] == "alice" and seen["chunk-000"] == GLOBAL_OWNER
    assert "must not be returned" not in str(batches)


async def test_deleting_by_the_scanned_id_removes_the_point(store) -> None:
    await store.ensure_index(IDENTITY)
    await store.upsert(IDENTITY, [_point("a", "alice"), _point("b", "alice")])
    await store.delete(IDENTITY, point_ids=["a"])
    assert [pid for batch in [b async for b in store.scan_points(IDENTITY)] for pid, _ in batch] == ["b"]


async def test_an_index_that_does_not_exist_scans_as_empty(store) -> None:
    assert [b async for b in store.scan_points(IndexIdentity("missing", 1, "m", 4))] == []
