"""KAN-230, the parts that need no database: quota arithmetic, env parsing, the migration, and that
the purge is wired where the other retention jobs are."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from services import sync_retention as sr

BACKEND = Path(__file__).resolve().parents[2]


class TestQuota:
    def test_a_person_below_both_limits_may_add(self) -> None:
        quota = sr.SyncQuota(max_rows=10, max_ciphertext_bytes=1000)
        assert quota.refusal(sr.Usage(rows=9, ciphertext_bytes=900), adding_bytes=100) is None

    def test_the_row_limit_refuses_at_the_limit_not_after_it(self) -> None:
        quota = sr.SyncQuota(max_rows=10, max_ciphertext_bytes=0)
        assert quota.refusal(sr.Usage(rows=10, ciphertext_bytes=0), adding_bytes=0) is not None
        assert quota.refusal(sr.Usage(rows=9, ciphertext_bytes=0), adding_bytes=0) is None

    def test_the_byte_limit_counts_what_the_push_would_add(self) -> None:
        quota = sr.SyncQuota(max_rows=0, max_ciphertext_bytes=1000)
        assert quota.refusal(sr.Usage(rows=1, ciphertext_bytes=900), adding_bytes=101) is not None
        assert quota.refusal(sr.Usage(rows=1, ciphertext_bytes=900), adding_bytes=100) is None

    def test_zero_means_unlimited(self) -> None:
        assert sr.SyncQuota(0, 0).refusal(sr.Usage(10**9, 10**12), adding_bytes=10**9) is None

    def test_only_enc_string_values_count_as_ciphertext(self) -> None:
        payload = {"title_enc": "abcd", "description_enc": None, "priority": "x" * 500, "n_enc": 7}
        assert sr.payload_ciphertext_bytes(payload) == 4
        assert sr.payload_ciphertext_bytes(None) == 0
        assert sr.payload_ciphertext_bytes({"t_enc": "é"}) == 2, "bytes, not characters"


class TestEnvironment:
    def test_defaults(self, monkeypatch) -> None:
        for name in ("AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS", "AURA_SYNC_MAX_ROWS_PER_USER",
                     "AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER"):
            monkeypatch.delenv(name, raising=False)
        assert sr.tombstone_max_age_days() == 90
        quota = sr.quota_from_env()
        assert (quota.max_rows, quota.max_ciphertext_bytes) == (250_000, 512 * 1024 * 1024)

    def test_overrides_and_garbage(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS", "30")
        monkeypatch.setenv("AURA_SYNC_MAX_ROWS_PER_USER", "not-a-number")
        monkeypatch.setenv("AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER", "-5")
        assert sr.tombstone_max_age_days() == 30
        assert sr.quota_from_env().max_rows == 250_000, "a bad value falls back, it does not disable the limit"
        assert sr.quota_from_env().max_ciphertext_bytes == 512 * 1024 * 1024, "only an explicit 0 turns a limit off"


class TestWiring:
    def test_the_purge_is_a_beat_task_and_a_script(self) -> None:
        assert 'name="tasks.purge_sync_tombstones_task"' in (BACKEND / "tasks.py").read_text()
        assert "tasks.purge_sync_tombstones_task" in (BACKEND / "celery_app.py").read_text()
        ast.parse((BACKEND / "scripts" / "sync_tombstone_gc.py").read_text())

    def test_the_watermark_table_has_a_reversible_migration(self) -> None:
        text = (BACKEND / "alembic" / "versions" / "0058_sync_state.py").read_text()
        assert 'down_revision: Union[str, None] = "0057"' in text
        assert "CREATE TABLE IF NOT EXISTS aura_sync_state" in text and "DROP TABLE IF EXISTS aura_sync_state" in text

    @pytest.mark.parametrize("name", ["MAX_PULL_LIMIT", "MAX_PUSH_MUTATIONS"])
    def test_the_pull_and_push_bounds_still_exist(self, name) -> None:
        from api.v2 import sync

        assert getattr(sync, name) > 0
