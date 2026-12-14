"""A forced knowledge source round-trips through Postgres (migration 0057, ADR-078).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` is set. The in-memory registry
proves the rules (``tests/unit/test_source_licence_override.py``); this proves the SQL on a
database built by ``alembic upgrade head``: the ``overridden`` status passes the CHECK, the
override record is written on register and on a provenance update, a later partial update keeps
it, and it reads back as the same mapping.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_sources import PostgresSourceRegistry
from aura_core.domain.knowledge import (
    DEFAULT_ALLOWED_LICENSES,
    KnowledgeSource,
    LicenseStatus,
    SourceType,
)
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")

_RECORD = {
    "by": "root@example.com",
    "by_user_id": "root",
    "at": "2026-12-13T22:00:00+00:00",
    "reason": "Owner's licensed copy",
    "skipped_checks": ["licence_not_on_allow_list"],
    "license_spdx": "CC-BY-NC-4.0",
}


@pytest.fixture
async def registry():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "source_override") as url:
        yield PostgresSourceRegistry(url)


async def test_a_forced_source_is_stored_and_read_back(registry) -> None:
    await registry.register(KnowledgeSource(
        id="forced", type=SourceType.WEB, uri="https://example.com/a",
        license_spdx="CC-BY-NC-4.0", license_status=LicenseStatus.OVERRIDDEN,
        license_override=_RECORD,
    ))
    stored = await registry.get("forced")
    assert stored.license_status is LicenseStatus.OVERRIDDEN
    assert dict(stored.license_override) == _RECORD
    assert stored.permits_global_corpus(DEFAULT_ALLOWED_LICENSES)


async def test_an_update_can_force_and_a_later_edit_keeps_the_record(registry) -> None:
    await registry.register(KnowledgeSource(id="plain", type=SourceType.WEB, uri="https://example.com/b"))
    assert (await registry.get("plain")).license_override is None
    await registry.update_provenance(
        "plain", license_status=LicenseStatus.OVERRIDDEN, license_override=_RECORD
    )
    await registry.update_provenance("plain", publisher="Example Org")
    stored = await registry.get("plain")
    assert stored.publisher == "Example Org"
    assert stored.license_status is LicenseStatus.OVERRIDDEN
    assert dict(stored.license_override) == _RECORD
