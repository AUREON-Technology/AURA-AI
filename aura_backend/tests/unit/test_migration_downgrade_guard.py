"""KAN-80: a downgrade that deletes data needs an explicit opt-in, for every such revision.

Pure unit tests over the revision files and the guard; the same guard running under a real
``alembic downgrade`` against Postgres is in ``tests/load/test_migration_data_guards_postgres.py``.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from infrastructure.db import downgrade_guard as guard

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _step(revision: str, *, downgrade: bool = True):
    return SimpleNamespace(revision=SimpleNamespace(revision=revision), is_downgrade=downgrade)


def _write(directory: Path, name: str, revision: str, downgrade_body: str) -> None:
    (directory / name).write_text(
        f'revision = "{revision}"\ndown_revision = None\n\n'
        f"def upgrade():\n    pass\n\ndef downgrade():\n    {downgrade_body}\n"
    )


class TestClassification:
    @pytest.mark.parametrize("body", [
        'op.execute("DROP TABLE aura_things")',
        'op.execute("drop table if exists aura_things")',
        'op.drop_table("things")',
        'op.drop_column("users", "timezone")',
        'op.execute("ALTER TABLE users DROP COLUMN timezone")',
        'op.execute("DELETE FROM aura_things WHERE kind = 1")',
        'op.execute("TRUNCATE aura_things")',
    ])
    def test_data_deleting_downgrades_are_flagged(self, tmp_path, body) -> None:
        _write(tmp_path, "0001_x.py", "0001", body)
        assert guard.destructive_revisions(tmp_path) == {"0001": "0001_x.py"}

    @pytest.mark.parametrize("body", [
        'op.execute("DROP INDEX idx_things")',
        'op.execute("ALTER TABLE users ALTER COLUMN a DROP NOT NULL")',
        "pass",
    ])
    def test_harmless_downgrades_are_not(self, tmp_path, body) -> None:
        _write(tmp_path, "0001_x.py", "0001", body)
        assert guard.destructive_revisions(tmp_path) == {}

    def test_only_the_downgrade_body_counts_not_the_upgrade(self, tmp_path) -> None:
        (tmp_path / "0001_x.py").write_text(
            'revision = "0001"\n\ndef upgrade():\n    op.execute("DROP TABLE legacy")\n\n'
            'def downgrade():\n    pass\n'
        )
        assert guard.destructive_revisions(tmp_path) == {}

    def test_sql_kept_in_a_module_constant_the_downgrade_loops_over_is_seen(self, tmp_path) -> None:
        """Revisions 0031-0033, 0037, 0044, 0045 and 0047-0049 keep their undo SQL in a tuple that
        ``downgrade()`` only iterates; scanning the function body alone called them harmless."""
        (tmp_path / "0001_x.py").write_text(
            'revision = "0001"\n\nDOWNGRADE_STATEMENTS = (\n    "DROP TABLE aura_things",\n)\n\n'
            "def upgrade():\n    pass\n\n"
            "def downgrade():\n    for statement in DOWNGRADE_STATEMENTS:\n        op.execute(statement)\n"
        )
        assert guard.destructive_revisions(tmp_path) == {"0001": "0001_x.py"}

    def test_it_follows_a_helper_function_and_a_constant_the_helper_uses(self, tmp_path) -> None:
        (tmp_path / "0001_x.py").write_text(
            'revision = "0001"\n\nTABLES = ("a", "b")\n\n'
            "def _undo():\n    for t in TABLES:\n        op.execute(f'DROP TABLE {t}')\n\n"
            "def upgrade():\n    pass\n\ndef downgrade():\n    _undo()\n"
        )
        assert guard.destructive_revisions(tmp_path) == {"0001": "0001_x.py"}

    def test_a_constant_only_the_upgrade_uses_does_not_count(self, tmp_path) -> None:
        (tmp_path / "0001_x.py").write_text(
            'revision = "0001"\n\nUPGRADE_SQL = "DROP TABLE legacy"\n\n'
            "def upgrade():\n    op.execute(UPGRADE_SQL)\n\ndef downgrade():\n    pass\n"
        )
        assert guard.destructive_revisions(tmp_path) == {}

    def test_every_revision_that_drops_data_through_a_constant_is_now_flagged(self) -> None:
        flagged = guard.destructive_revisions(VERSIONS)
        for revision in ("0031", "0032", "0033", "0037", "0044", "0045", "0047", "0048", "0049"):
            assert revision in flagged, revision

    def test_the_real_history_has_many_destructive_revisions(self) -> None:
        found = guard.destructive_revisions(VERSIONS)
        assert len(found) >= 30
        # 0019 guarded itself already; the global guard now covers it too
        assert "0019" in found and "0001" in found


class TestCheck:
    DESTRUCTIVE = {"0019": "0019_user_data_keys.py"}

    def test_downgrading_past_a_destructive_revision_is_refused(self) -> None:
        with pytest.raises(guard.DestructiveDowngradeRefused) as excinfo:
            guard.check_steps([_step("0020"), _step("0019")], self.DESTRUCTIVE, environ={})
        message = str(excinfo.value)
        assert "0019" in message and "AURA_ALLOW_DESTRUCTIVE_DOWNGRADE" in message
        assert "Nothing was changed" in message

    def test_the_environment_flag_allows_it(self) -> None:
        guard.check_steps([_step("0019")], self.DESTRUCTIVE, environ={guard.ENV_FLAG: "true"})

    def test_the_x_argument_allows_it(self) -> None:
        guard.check_steps([_step("0019")], self.DESTRUCTIVE, x_arguments={"allow_destructive": "true"}, environ={})

    @pytest.mark.parametrize("value", ["", "false", "0", "no", "maybe"])
    def test_anything_but_an_explicit_yes_does_not(self, value) -> None:
        with pytest.raises(guard.DestructiveDowngradeRefused):
            guard.check_steps([_step("0019")], self.DESTRUCTIVE, environ={guard.ENV_FLAG: value})

    def test_upgrades_are_never_refused(self) -> None:
        guard.check_steps([_step("0019", downgrade=False)], self.DESTRUCTIVE, environ={})

    def test_a_downgrade_that_touches_no_destructive_revision_runs(self) -> None:
        guard.check_steps([_step("0021")], self.DESTRUCTIVE, environ={})

    def test_the_wrapper_checks_before_returning_any_step(self, tmp_path) -> None:
        _write(tmp_path, "0001_x.py", "0001", 'op.drop_table("t")')
        wrapped = guard.guarded(lambda rev, ctx: [_step("0001")], tmp_path, {})
        with pytest.raises(guard.DestructiveDowngradeRefused):
            wrapped((), None)
