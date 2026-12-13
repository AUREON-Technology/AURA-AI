"""per-person daily tool usage counters (FR-TL-02, owner decision R15)

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-13

``aura_tool_usage``: one row per (person, tool, UTC day) holding how many calls the registry admitted.
The daily allowance for ``web_search`` and ``fetch_url`` is enforced against it, shared by interactive
turns, delegated work, ``research_topic`` and (later) unattended runs, and across gateway and worker
processes, which is why it is a table and not the cache: an evicted counter would hand back a spent
allowance. Written and read only by ``aura_core/adapters/postgres_tool_usage.py``.

``owner_key`` is the person's id (no foreign key: people are not rows in this database). Old days are
never read again; the adapter deletes rows older than seven days as it writes.

Downgrade drops the table, which restores 0055's schema exactly. It deletes the counts, so the
destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0056"
down_revision: Union[str, None] = "0055"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_tool_usage (
        owner_key  TEXT    NOT NULL,
        tool       TEXT    NOT NULL,
        day        DATE    NOT NULL,
        calls      INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (owner_key, tool, day),
        CONSTRAINT aura_tool_usage_calls CHECK (calls >= 0)
    )
    """,
    "CREATE INDEX IF NOT EXISTS aura_tool_usage_by_day ON aura_tool_usage (day)",
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_tool_usage",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
