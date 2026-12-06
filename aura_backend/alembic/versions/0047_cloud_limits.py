"""cloud sandbox consent, hours metering and owners (ADR-072 WP-05)

Revision ID: 0047
Revises: 0045
Create Date: 2026-12-06

* ``aura_cloud_consents``: agreement to the cloud notice, one row per person (a withdrawal keeps the
  row; account erasure deletes it). Same shape as ``aura_engineer_consents``.
* ``aura_sandbox_usage``: one row per sandbox life, boot to destroy, keyed ``(key, sandbox_id)`` so
  a repeated boot or destroy changes nothing. ``scope_id`` is the workspace whose allowance it
  counts against (a team pools), ``NULL`` for staff.
* ``aura_cloud_sandboxes.owner_id``: whose sandbox it is, so erasure finds a person's sandboxes and
  checkpoints, and a person's running count is one query. Nullable: rows from before this revision
  have no owner and are reached through their workspace row.

Additive only, so an older gateway worker keeps working during a rolling deploy.

**Numbering.** ``0046`` (WP-03, the session record) was not on ``main`` when this was written, so
``down_revision`` is ``0045``, the head then. Whichever of the two merges second re-points its
``down_revision`` at the other and the chain stays linear.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0047"
down_revision: Union[str, None] = "0045"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_cloud_consents (
        user_id         TEXT        PRIMARY KEY CHECK (length(user_id) > 0),
        notice_version  TEXT        NOT NULL,
        accepted_at     TIMESTAMPTZ NOT NULL,
        withdrawn_at    TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_sandbox_usage (
        key         TEXT        NOT NULL CHECK (length(key) > 0),
        sandbox_id  TEXT        NOT NULL CHECK (length(sandbox_id) > 0),
        owner_id    TEXT,
        scope_id    TEXT,
        started_at  TIMESTAMPTZ NOT NULL,
        ended_at    TIMESTAMPTZ,
        PRIMARY KEY (key, sandbox_id),
        CHECK (ended_at IS NULL OR ended_at >= started_at)
    )
    """,
    "CREATE INDEX IF NOT EXISTS aura_sandbox_usage_scope ON aura_sandbox_usage (scope_id, started_at)",
    "CREATE INDEX IF NOT EXISTS aura_sandbox_usage_owner ON aura_sandbox_usage (owner_id)",
    "CREATE INDEX IF NOT EXISTS aura_sandbox_usage_open ON aura_sandbox_usage (key) WHERE ended_at IS NULL",
    "ALTER TABLE aura_cloud_sandboxes ADD COLUMN IF NOT EXISTS owner_id TEXT",
    "CREATE INDEX IF NOT EXISTS aura_cloud_sandboxes_owner ON aura_cloud_sandboxes (owner_id)",
)

DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS aura_cloud_sandboxes_owner",
    "ALTER TABLE aura_cloud_sandboxes DROP COLUMN IF EXISTS owner_id",
    "DROP TABLE IF EXISTS aura_sandbox_usage",
    "DROP TABLE IF EXISTS aura_cloud_consents",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
