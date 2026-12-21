"""Pre-deploy migrations must not block live traffic (KAN-256, audit A-07).

* the timeouts and the lock-only retry are plain functions, tested here;
* ``alembic/env.py`` must actually use them (a refactor that dropped the call would silently turn the
  protection off, and nothing else would notice) -- pinned by reading the file, because ``env.py`` runs
  only under the Alembic CLI;
* every revision *after* ``BASELINE`` must be safe for a rolling deploy: additive, and no index on an
  existing table built with a lock that blocks writes. A revision that needs otherwise says so with a
  ``# rolling-deploy: allow <reason>`` line, which puts the decision in the diff for a reviewer.

The real-database half (a held lock, the retry succeeding once it is released, a roundtrip with rows) is
``tests/load/test_migration_safety_postgres.py``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from infrastructure.db.migration_safety import (
    DEFAULT_LOCK_TIMEOUT, DEFAULT_STATEMENT_TIMEOUT, is_lock_timeout, migration_server_settings,
    retry_on_lock_timeout,
)

BACKEND = Path(__file__).resolve().parents[2]
VERSIONS = BACKEND / "alembic" / "versions"
#: Revisions up to and including this one predate the convention; later ones are held to it.
BASELINE = "0058"
ALLOW_MARKER = "# rolling-deploy: allow"


class _PgError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class _Wrapped(Exception):
    """Shaped like SQLAlchemy's DBAPIError: the driver's error is ``.orig``."""

    def __init__(self, orig: BaseException) -> None:
        super().__init__("wrapped")
        self.orig = orig


class TestTimeouts:
    def test_defaults(self) -> None:
        assert migration_server_settings({}) == {
            "lock_timeout": DEFAULT_LOCK_TIMEOUT, "statement_timeout": DEFAULT_STATEMENT_TIMEOUT,
        }

    def test_the_statement_timeout_stays_below_the_predeploy_scripts_own(self) -> None:
        script = (BACKEND / "scripts" / "railway-predeploy.sh").read_text()
        outer = int(re.search(r'AURA_MIGRATION_TIMEOUT_S:-(\d+)', script).group(1))
        assert int(DEFAULT_STATEMENT_TIMEOUT.rstrip("s")) < outer, "Postgres must cancel before the client is killed"

    def test_overridden_and_switched_off(self) -> None:
        env = {"AURA_MIGRATION_LOCK_TIMEOUT": "20s", "AURA_MIGRATION_STATEMENT_TIMEOUT": "0"}
        assert migration_server_settings(env) == {"lock_timeout": "20s", "statement_timeout": "0"}
        assert migration_server_settings({"AURA_MIGRATION_LOCK_TIMEOUT": " "})["lock_timeout"] == DEFAULT_LOCK_TIMEOUT


class TestRetry:
    def test_a_lock_timeout_is_recognised_through_wrapping(self) -> None:
        assert is_lock_timeout(_PgError("55P03"))
        assert is_lock_timeout(_Wrapped(_PgError("55P03")))
        assert not is_lock_timeout(_PgError("23505"))
        assert not is_lock_timeout(RuntimeError("boom"))
        assert not is_lock_timeout(None)

    async def test_it_retries_only_a_lock_timeout_and_then_succeeds(self) -> None:
        calls, slept = [], []

        async def run() -> str:
            calls.append(1)
            if len(calls) < 3:
                raise _Wrapped(_PgError("55P03"))
            return "done"

        async def sleep(seconds: float) -> None:
            slept.append(seconds)

        assert await retry_on_lock_timeout(run, delays=(1.0, 2.0), sleep=sleep, log=lambda m: None) == "done"
        assert len(calls) == 3 and slept == [1.0, 2.0]

    async def test_it_gives_up_after_the_last_delay(self) -> None:
        calls = []

        async def run() -> None:
            calls.append(1)
            raise _PgError("55P03")

        async def sleep(seconds: float) -> None:
            return None

        with pytest.raises(_PgError):
            await retry_on_lock_timeout(run, delays=(0.0, 0.0), sleep=sleep, log=lambda m: None)
        assert len(calls) == 3

    async def test_any_other_failure_is_raised_at_once(self) -> None:
        calls = []

        async def run() -> None:
            calls.append(1)
            raise _PgError("42P01")

        async def sleep(seconds: float) -> None:
            raise AssertionError("must not wait")

        with pytest.raises(_PgError):
            await retry_on_lock_timeout(run, sleep=sleep, log=lambda m: None)
        assert len(calls) == 1


def test_env_py_applies_the_timeouts_and_the_retry() -> None:
    text = (BACKEND / "alembic" / "env.py").read_text()
    assert "server_settings" in text and "migration_server_settings()" in text, "the timeouts are not set"
    assert "retry_on_lock_timeout(" in text, "the lock-timeout retry is not used"


# -- the rolling-deploy convention ----------------------------------------------------------------


def _revisions_after_baseline() -> list[Path]:
    return sorted(p for p in VERSIONS.glob("*.py") if p.name[:4].isdigit() and p.name[:4] > BASELINE)


def _upgrade_sql(path: Path) -> str:
    """The SQL strings the revision's ``upgrade`` can run: constants inside ``upgrade()`` and module-level
    ``UPGRADE*`` assignments (the repo's two styles)."""
    tree = ast.parse(path.read_text())
    strings: list[str] = []

    def collect(node: ast.AST) -> None:
        strings.extend(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))

    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "upgrade":
            collect(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id.startswith("UPGRADE") for t in node.targets):
            collect(node)
    return "\n".join(strings)


_UNSAFE = (
    (r"\bDROP\s+COLUMN\b", "drops a column the previous release may still read"),
    (r"\bDROP\s+TABLE\b", "drops a table the previous release may still use"),
    (r"\bRENAME\b", "renames something the previous release may still name"),
    (r"\bSET\s+NOT\s+NULL\b", "adds NOT NULL, which the previous release may violate and which scans the table"),
    (r"\bALTER\s+COLUMN\s+\S+\s+(?:SET\s+DATA\s+)?TYPE\b", "rewrites a column's type (full table rewrite under a lock)"),
    (r"\bTRUNCATE\b", "empties a table"),
)


@pytest.mark.parametrize("path", _revisions_after_baseline(), ids=lambda p: p.name)
def test_new_revisions_are_safe_for_a_rolling_deploy(path: Path) -> None:
    if ALLOW_MARKER in path.read_text():
        pytest.skip(f"{path.name} opts out with {ALLOW_MARKER!r}")
    sql = _upgrade_sql(path)
    problems = [why for pattern, why in _UNSAFE if re.search(pattern, sql, re.IGNORECASE)]
    created = {m.lower() for m in re.findall(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)", sql, re.IGNORECASE)}
    for match in re.finditer(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?!CONCURRENTLY)(?:IF\s+NOT\s+EXISTS\s+)?\w+\s+ON\s+(\w+)", sql, re.IGNORECASE):
        if match.group(1).lower() not in created:
            problems.append(
                f"builds an index on existing table {match.group(1)} with a lock that blocks writes: use "
                "infrastructure.db.migration_safety.create_index_concurrently")
    assert not problems, (
        f"{path.name} is not safe to run while the previous release serves: " + "; ".join(problems)
        + f". If it must, add a '{ALLOW_MARKER} <reason>' comment."
    )


def test_the_convention_catches_an_unsafe_revision(tmp_path: Path) -> None:
    unsafe = tmp_path / "0099_x.py"
    unsafe.write_text('def upgrade():\n    op.execute("ALTER TABLE t DROP COLUMN c")\n'
                      '    op.execute("CREATE INDEX i ON big (a)")\n')
    sql = _upgrade_sql(unsafe)
    assert re.search(_UNSAFE[0][0], sql, re.IGNORECASE)
    assert re.search(r"CREATE\s+INDEX\s+(?!CONCURRENTLY)\w+\s+ON\s+big", sql, re.IGNORECASE)


def test_an_interrupted_concurrent_index_is_rebuilt_not_skipped(monkeypatch) -> None:
    """Review of 0059 (2026-12-21): a build cut off by a timeout leaves an INVALID index that
    ``IF NOT EXISTS`` would skip on the retry; it is dropped concurrently first."""
    import contextlib

    from infrastructure.db import migration_safety

    ran: list[str] = []

    class _Context:
        as_sql = False

        @contextlib.contextmanager
        def autocommit_block(self):
            yield

    class _Op:
        def get_context(self):
            return _Context()

        def execute(self, sql):
            ran.append(sql)

    import alembic

    monkeypatch.setattr(alembic, "op", _Op(), raising=False)
    monkeypatch.setattr(migration_safety, "_index_is_invalid", lambda name: name == "ix_broken")
    migration_safety.create_index_concurrently("ix_broken", "tasks", ["user_id"])
    migration_safety.create_index_concurrently("ix_fine", "tasks", ["user_id"])
    assert ran[0] == "DROP INDEX CONCURRENTLY IF EXISTS ix_broken"
    assert ran[1].startswith("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_broken")
    assert ran[2].startswith("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_fine") and len(ran) == 3
