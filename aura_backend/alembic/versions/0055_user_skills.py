"""user skills: skills a person approved, and skills found online waiting for approval (ADR-076)

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-12

Read and written by ``aura_core/adapters/postgres_skills.py``, which issues no DDL of its own (one
schema authority, CB-20). AURA's own library skills are code (``aura_core/skills/library``); these
tables hold only what one person approved from a source the operator listed.

* ``owner_id`` is the ``UserId`` string form; every read and write is scoped to it.
* ``body`` is the skill's text, capped at 64 KiB by a CHECK as well as by the code. Text only:
  nothing in these tables is ever run.
* ``source`` is where the text came from (``owner/repo/path/SKILL.md``). A source is proposed to a
  person once: the unique index on ``(owner_id, source)`` keeps a dismissed one dismissed.

Nothing existing is touched. Downgrade drops both tables.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0055"
down_revision: Union[str, None] = "0054"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    r"""
    CREATE TABLE IF NOT EXISTS aura_user_skills (
        id           UUID        PRIMARY KEY,
        owner_id     TEXT        NOT NULL CHECK (length(owner_id) > 0),
        name         TEXT        NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
        description  TEXT        NOT NULL DEFAULT '' CHECK (length(description) <= 500),
        body         TEXT        NOT NULL CHECK (octet_length(body) <= 65536),
        source       TEXT        NOT NULL CHECK (length(source) BETWEEN 1 AND 300),
        created_at   TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_user_skills_owner_created ON aura_user_skills (owner_id, created_at)",
    r"""
    CREATE TABLE IF NOT EXISTS aura_skill_proposals (
        id           UUID        PRIMARY KEY,
        owner_id     TEXT        NOT NULL CHECK (length(owner_id) > 0),
        name         TEXT        NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
        description  TEXT        NOT NULL DEFAULT '' CHECK (length(description) <= 500),
        body         TEXT        NOT NULL CHECK (octet_length(body) <= 65536),
        source       TEXT        NOT NULL CHECK (length(source) BETWEEN 1 AND 300),
        status       TEXT        NOT NULL CHECK (status IN ('pending', 'approved', 'dismissed')),
        created_at   TIMESTAMPTZ NOT NULL,
        decided_at   TIMESTAMPTZ
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_skill_proposals_owner_source ON aura_skill_proposals (owner_id, source)",
    "CREATE INDEX IF NOT EXISTS ix_aura_skill_proposals_owner_status ON aura_skill_proposals (owner_id, status, created_at)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS aura_skill_proposals")
    op.execute("DROP TABLE IF EXISTS aura_user_skills")
