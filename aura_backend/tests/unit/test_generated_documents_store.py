"""ADR-074: GeneratedDocumentStore, run against every adapter.

The in-memory adapter runs in the default suite. The Postgres adapter runs under ``-m load`` with
``AURA_TEST_DATABASE_URL`` set, on a database built by ``alembic upgrade head`` (never by an adapter).
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from aura_core.adapters.field_crypto import ENVELOPE_PREFIX, FieldCipher
from aura_core.adapters.generated_documents import InMemoryGeneratedDocumentStore
from aura_core.domain.errors import ConflictError, DataIntegrityError, ValidationError
from aura_core.domain.generated_documents import (
    DocumentLimits,
    GeneratedDocument,
    GeneratedDocumentQuotaError,
    check_quota,
    OwnerUsage,
    new_document_id,
)

T0 = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
_PG_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
ARABIC_TITLE = "تقرير الربع الأول: ملخص المبيعات"
BIG = DocumentLimits(max_document_bytes=1_000_000, max_documents=50, max_total_bytes=10_000_000)


def pdf(extra: int = 0) -> bytes:
    """A small byte string that looks like a PDF to the content check (a real file comes from WP3)."""
    return b"%PDF-1.7\n" + b"x" * extra + b"\n%%EOF\n"


def doc(owner: str = "u1", *, data: bytes | None = None, title: str = "Report", at: datetime = T0,
        document_id: str | None = None, source_kind: str = "chat", source_id: str = "turn-1",
        language: str = "en") -> tuple[GeneratedDocument, bytes]:
    data = pdf() if data is None else data
    record = GeneratedDocument(
        id=document_id or new_document_id(), owner_id=owner, title=title, media_type="application/pdf",
        language=language, page_count=1, size_bytes=len(data), source_kind=source_kind,
        source_id=source_id, created_at=at,
    )
    return record, data


class _Memory:
    async def __aenter__(self):
        return InMemoryGeneratedDocumentStore()

    async def __aexit__(self, *exc):
        return None


class _Postgres:
    """A real Postgres, migrated by Alembic, with a real key so every row is sealed."""

    key = Fernet.generate_key().decode()

    async def __aenter__(self):
        from aura_core.adapters.postgres_generated_documents import PostgresGeneratedDocumentStore
        from aura_core.adapters.postgres_store import PostgresPool
        from tests.postgres_migrations import migrated_database

        if not _PG_URL:
            pytest.skip("AURA_TEST_DATABASE_URL is not set")
        self._db = migrated_database(_PG_URL, "gendocs")
        self.url = await self._db.__aenter__()
        self._pool = PostgresPool(self.url, min_size=1, max_size=4)
        self.cipher = FieldCipher([self.key])
        return PostgresGeneratedDocumentStore(self.url, pool=self._pool, cipher=self.cipher)

    async def __aexit__(self, *exc):
        await self._pool.close()
        await self._db.__aexit__(*exc)


@pytest.fixture(params=[pytest.param(_Memory, id="memory"), pytest.param(_Postgres, id="postgres", marks=pytest.mark.load)])
async def env(request):
    backend = request.param()
    async with backend as store:
        yield store, backend


# -- the contract, on every adapter -------------------------------------------------------------


async def test_put_get_read_list_delete(env) -> None:
    store, _ = env
    record, data = doc(title=ARABIC_TITLE, language="ar", data=pdf(2000))
    assert await store.put(record, data, BIG) == record

    assert await store.get("u1", record.id) == record
    got, body = await store.read("u1", record.id)
    assert got == record and body == data
    assert [d.id for d in await store.list("u1", 10)] == [record.id]
    assert (await store.usage("u1")).documents == 1

    assert await store.delete("u1", record.id) is True
    assert await store.get("u1", record.id) is None
    assert await store.read("u1", record.id) is None
    assert await store.delete("u1", record.id) is False
    assert await store.list("u1", 10) == []


async def test_arabic_title_and_binary_content_round_trip_exactly(env) -> None:
    store, _ = env
    binary = b"%PDF-1.7\n" + bytes(range(256)) * 40 + b"\x00\xff\x00\n%%EOF\n"
    record, _ = doc(title=ARABIC_TITLE, data=binary, language="ar")
    await store.put(record, binary, BIG)
    got, body = await store.read("u1", record.id)
    assert got.title == ARABIC_TITLE and got.language == "ar"
    assert body == binary


async def test_another_persons_library_is_invisible(env) -> None:
    store, _ = env
    mine, data = doc("alice")
    theirs, data2 = doc("bob")
    await store.put(mine, data, BIG)
    await store.put(theirs, data2, BIG)

    assert await store.get("bob", mine.id) is None
    assert await store.read("bob", mine.id) is None
    assert await store.delete("bob", mine.id) is False
    assert await store.get("alice", mine.id) == mine           # the failed delete did nothing
    assert [d.id for d in await store.list("bob", 10)] == [theirs.id]
    assert (await store.usage("alice")).documents == 1


async def test_delete_all_for_owner_touches_only_that_owner(env) -> None:
    store, _ = env
    for _ in range(3):
        await store.put(*doc("alice"), BIG)
    keep, data = doc("bob")
    await store.put(keep, data, BIG)

    assert await store.delete_all_for_owner("alice") == 3
    assert await store.delete_all_for_owner("alice") == 0
    assert await store.list("alice", 10) == []
    assert [d.id for d in await store.list("bob", 10)] == [keep.id]


async def test_listing_is_newest_first_and_pages_without_gaps_or_repeats(env) -> None:
    store, _ = env
    same_instant = [doc("u1", at=T0, title=f"same {i}") for i in range(3)]
    older = [doc("u1", at=T0 - timedelta(hours=h), title=f"old {h}") for h in (1, 2)]
    for record, data in [*same_instant, *older]:
        await store.put(record, data, BIG)

    everything = await store.list("u1", 10)
    assert len(everything) == 5
    assert [(d.created_at, d.id) for d in everything] == sorted(
        [(d.created_at, d.id) for d in everything], reverse=True)

    seen, cursor = [], None
    while True:
        page = await store.list("u1", 2, cursor)
        if not page:
            break
        seen += [d.id for d in page]
        cursor = (page[-1].created_at, page[-1].id)
    assert seen == [d.id for d in everything]
    assert await store.list("u1", 0) == []


async def test_bytes_that_are_not_what_the_record_says_are_refused_and_nothing_is_stored(env) -> None:
    store, _ = env
    record, data = doc()
    with pytest.raises(ValidationError):
        await store.put(replace(record, size_bytes=len(data) + 1), data, BIG)      # wrong size
    with pytest.raises(ValidationError):
        await store.put(record, b"", BIG)                                          # empty
    notpdf = b"<html>not a pdf</html>"
    with pytest.raises(ValidationError):
        await store.put(replace(record, size_bytes=len(notpdf)), notpdf, BIG)      # not a PDF
    assert await store.list("u1", 10) == []


async def test_a_taken_id_is_a_conflict_and_the_first_document_is_untouched(env) -> None:
    store, _ = env
    first, data = doc("alice", title="first")
    await store.put(first, data, BIG)
    with pytest.raises(ConflictError):
        await store.put(replace(first, owner_id="bob", title="second"), data, BIG)
    got, body = await store.read("alice", first.id)
    assert got.title == "first" and body == data
    assert await store.get("bob", first.id) is None


# -- quotas -------------------------------------------------------------------------------------


async def test_per_file_cap_is_inclusive_at_the_limit_and_refuses_one_byte_over(env) -> None:
    store, _ = env
    limits = DocumentLimits(max_document_bytes=1000, max_documents=10, max_total_bytes=100_000)
    at_cap = pdf(1000 - len(pdf()))
    assert len(at_cap) == 1000
    await store.put(*doc(data=at_cap), limits)
    over = pdf(1001 - len(pdf()))
    with pytest.raises(GeneratedDocumentQuotaError) as refused:
        await store.put(*doc(data=over), limits)
    assert refused.value.details["limit"] == "document_bytes" and refused.value.details["max"] == 1000
    assert (await store.usage("u1")).documents == 1


async def test_count_cap_refuses_the_one_past_it_and_a_delete_makes_room(env) -> None:
    store, _ = env
    limits = DocumentLimits(max_document_bytes=10_000, max_documents=2, max_total_bytes=1_000_000)
    first, d1 = doc()
    await store.put(first, d1, limits)
    await store.put(*doc(), limits)
    with pytest.raises(GeneratedDocumentQuotaError) as refused:
        await store.put(*doc(), limits)
    assert refused.value.details["limit"] == "documents"
    assert (await store.usage("u1")).documents == 2

    await store.delete("u1", first.id)
    await store.put(*doc(), limits)                                      # room again
    assert (await store.usage("u1")).documents == 2


async def test_total_bytes_cap_counts_what_is_stored(env) -> None:
    store, _ = env
    limits = DocumentLimits(max_document_bytes=10_000, max_documents=100, max_total_bytes=2500)
    await store.put(*doc(data=pdf(1000)), limits)
    await store.put(*doc(data=pdf(1000)), limits)
    with pytest.raises(GeneratedDocumentQuotaError) as refused:
        await store.put(*doc(data=pdf(1000)), limits)
    assert refused.value.details["limit"] == "total_bytes"
    assert (await store.usage("u1")).documents == 2


async def test_one_persons_quota_is_not_anothers(env) -> None:
    store, _ = env
    limits = DocumentLimits(max_document_bytes=10_000, max_documents=1, max_total_bytes=1_000_000)
    await store.put(*doc("alice"), limits)
    await store.put(*doc("bob"), limits)                                 # bob's own first one
    with pytest.raises(GeneratedDocumentQuotaError):
        await store.put(*doc("alice"), limits)


async def test_concurrent_creates_cannot_both_slip_under_a_limit(env) -> None:
    store, _ = env
    limits = DocumentLimits(max_document_bytes=10_000, max_documents=1, max_total_bytes=1_000_000)
    results = await asyncio.gather(*(store.put(*doc(), limits) for _ in range(4)), return_exceptions=True)
    assert sum(1 for r in results if isinstance(r, GeneratedDocument)) == 1
    assert sum(1 for r in results if isinstance(r, GeneratedDocumentQuotaError)) == 3
    assert (await store.usage("u1")).documents == 1


# -- domain rules (adapter-independent) ---------------------------------------------------------


def test_a_record_that_breaks_a_rule_cannot_be_built() -> None:
    record, _ = doc()
    bad = [
        {"id": "doc_short"}, {"owner_id": ""}, {"title": "   "}, {"title": "x" * 201}, {"title": "a\x00b"},
        {"media_type": "text/html"}, {"language": "EN"}, {"language": "arabic"}, {"page_count": 0},
        {"size_bytes": 0}, {"source_kind": "email"}, {"source_id": "y" * 201},
    ]
    for change in bad:
        with pytest.raises(ValidationError):
            replace(record, **change)


def test_limits_must_be_positive_and_the_quota_rule_is_one_function() -> None:
    with pytest.raises(ValidationError):
        DocumentLimits(max_documents=0)
    limits = DocumentLimits(max_document_bytes=10, max_documents=1, max_total_bytes=10)
    check_quota(OwnerUsage(0, 0), 10, limits)                            # exactly at every limit: allowed
    for usage, size, which in [(OwnerUsage(0, 0), 11, "document_bytes"), (OwnerUsage(1, 0), 1, "documents"),
                               (OwnerUsage(0, 5), 6, "total_bytes")]:
        with pytest.raises(GeneratedDocumentQuotaError) as refused:
            check_quota(usage, size, limits)
        assert refused.value.details["limit"] == which


def test_the_quota_error_is_a_409_with_its_own_kind() -> None:
    err = GeneratedDocumentQuotaError("full")
    assert (err.http_status, err.kind) == (409, "generated_document_quota")


# -- Postgres only: what is on disk -------------------------------------------------------------


@pytest.mark.load
async def test_title_and_bytes_are_sealed_in_the_table_and_the_clear_columns_are_not() -> None:
    backend = _Postgres()
    async with backend as store:
        import asyncpg

        record, data = doc(title=ARABIC_TITLE, data=pdf(500))
        await store.put(record, data, BIG)
        conn = await asyncpg.connect(backend.url)
        try:
            row = await conn.fetchrow("SELECT title, content, size_bytes, language FROM aura_generated_documents")
        finally:
            await conn.close()
        assert row["title"].startswith(ENVELOPE_PREFIX) and ARABIC_TITLE not in row["title"]
        assert bytes(row["content"]).startswith(ENVELOPE_PREFIX.encode())
        assert b"%PDF" not in bytes(row["content"])
        assert row["size_bytes"] == len(data) and row["language"] == "en"     # plaintext size, clear language


@pytest.mark.load
async def test_a_row_moved_to_another_id_or_owner_is_refused_not_served() -> None:
    backend = _Postgres()
    async with backend as store:
        import asyncpg

        record, data = doc("alice")
        await store.put(record, data, BIG)
        other = new_document_id()
        conn = await asyncpg.connect(backend.url)
        try:
            await conn.execute("UPDATE aura_generated_documents SET id = $1", other)
        finally:
            await conn.close()
        with pytest.raises(DataIntegrityError):
            await store.read("alice", other)
        conn = await asyncpg.connect(backend.url)
        try:
            await conn.execute("UPDATE aura_generated_documents SET id = $1, owner_id = 'mallory'", record.id)
        finally:
            await conn.close()
        with pytest.raises(DataIntegrityError):
            await store.read("mallory", record.id)


@pytest.mark.load
async def test_a_second_store_on_the_same_database_reads_what_the_first_wrote() -> None:
    """Survives a process restart: nothing lives in the process."""
    backend = _Postgres()
    async with backend as store:
        from aura_core.adapters.postgres_generated_documents import PostgresGeneratedDocumentStore

        record, data = doc(data=pdf(4000))
        await store.put(record, data, BIG)
        fresh = PostgresGeneratedDocumentStore(backend.url, cipher=FieldCipher([backend.key]))
        try:
            assert (await fresh.read("u1", record.id))[1] == data
        finally:
            await fresh._pool.close()


@pytest.mark.load
async def test_without_the_key_a_sealed_row_is_refused_not_returned_as_ciphertext() -> None:
    backend = _Postgres()
    async with backend as store:
        from aura_core.adapters.postgres_generated_documents import PostgresGeneratedDocumentStore
        from aura_core.domain.errors import ConfigurationError

        record, data = doc()
        await store.put(record, data, BIG)
        keyless = PostgresGeneratedDocumentStore(backend.url, cipher=FieldCipher.disabled())
        try:
            with pytest.raises(ConfigurationError):
                await keyless.read("u1", record.id)
        finally:
            await keyless._pool.close()


# -- wiring -------------------------------------------------------------------------------------


async def test_the_container_wires_a_working_library(container) -> None:
    """A port nothing builds is a port nothing can reach: the container hands out a usable store."""
    store = container.generated_documents
    assert isinstance(store, InMemoryGeneratedDocumentStore)
    record, data = doc()
    await store.put(record, data, BIG)
    assert (await store.read("u1", record.id))[1] == data


def test_the_postgres_branch_builds_a_sealed_store_without_connecting(monkeypatch) -> None:
    """With a Postgres document backend the container builds the Postgres adapter, holding the
    shared cipher, and opens no connection until the first use (the lazy-adapter rule)."""
    from aura_core.adapters.postgres_generated_documents import PostgresGeneratedDocumentStore
    from aura_core.config import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_DOCUMENT_BACKEND", "postgres")
    monkeypatch.setenv("AURA_DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
    built = Container(load_settings(refresh=True, validate=False))
    store = built.generated_documents
    assert isinstance(store, PostgresGeneratedDocumentStore)
    assert store._cipher is built._field_cipher()
    assert store._pool._pool is None            # nothing connected
