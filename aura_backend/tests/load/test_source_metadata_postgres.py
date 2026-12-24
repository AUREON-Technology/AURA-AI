"""A source's metadata is merged, not replaced, on a real Postgres (2026-12-24).

The nightly refresh writes the articles it held back while a Super Admin changes the topics or allows
an article. Each write is one ``jsonb ||`` statement, so neither undoes the other.

Run: ``AURA_TEST_DATABASE_URL=postgresql://... pytest tests/load/test_source_metadata_postgres.py -m load``
"""

from __future__ import annotations

import asyncio
import os

import pytest

from aura_core.adapters.postgres_sources import PostgresSourceRegistry
from aura_core.domain.errors import NotFoundError
from aura_core.domain.knowledge import KnowledgeSource, SourceType
from tests.postgres_migrations import migrated_database

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")

pytestmark = [
    pytest.mark.load,
    pytest.mark.skipif(not _URL, reason="set AURA_TEST_DATABASE_URL to run"),
]


async def test_concurrent_metadata_writes_all_survive() -> None:
    async with migrated_database(_URL, "source_metadata") as url:
        registry = PostgresSourceRegistry(url)
        await registry.register(KnowledgeSource(
            id="wiki", type=SourceType.WEB, uri="https://ar.wikipedia.org/", metadata={"kept": 1}))
        await asyncio.gather(
            registry.update_metadata("wiki", {"topics": ["الفيزياء"]}),
            registry.update_metadata("wiki", {"held_back": [{"id": "d1", "title": "x", "uri": "u"}]}),
            registry.update_metadata("wiki", {"allowed_documents": ["d2"]}),
        )
        stored = await registry.get("wiki")
        assert dict(stored.metadata) == {
            "kept": 1, "topics": ["الفيزياء"], "held_back": [{"id": "d1", "title": "x", "uri": "u"}],
            "allowed_documents": ["d2"],
        }
        with pytest.raises(NotFoundError):
            await registry.update_metadata("nope", {"topics": []})
