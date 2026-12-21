"""approve-once permission rules (ADR-085)

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-21

``aura_permission_rules``: one row per saved allow, ask or deny rule a person made on an approval card or on
the Settings page. ``tool`` is an action kind (command, edit, clone, push) or a tool's own name; ``pattern``
is matched against the call's command, path, repository or branch, or is NULL for the whole tool. A ``chat``
rule names its chat (``session_id``) and ends with it (``expires_at``, 24 hours); an ``always`` rule is asked
again after 90 days (``expires_at``). Revoking keeps the row (``revoked_at``) so the audit trail stays
readable. ``owner_id`` has no foreign key (people are not rows here); account erasure deletes by owner. Read
and written only by ``aura_core/adapters/postgres_permission_rules.py``.

``aura_permission_settings``: the person's default mode for new chats, one row per person.

Additive. Downgrade drops both tables, which restores 0064's schema exactly; it deletes the rules, so the
destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0065"
down_revision: Union[str, None] = "0064"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_permission_rules (
        id          TEXT        PRIMARY KEY,
        owner_id    TEXT        NOT NULL,
        effect      TEXT        NOT NULL CHECK (effect IN ('allow', 'ask', 'deny')),
        tool        TEXT        NOT NULL,
        pattern     TEXT,
        scope       TEXT        NOT NULL CHECK (scope IN ('chat', 'always')),
        session_id  TEXT,
        agent_ref   TEXT,
        runs        TEXT        NOT NULL DEFAULT 'interactive',
        source      TEXT        NOT NULL DEFAULT 'card',
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at  TIMESTAMPTZ,
        revoked_at  TIMESTAMPTZ,
        CONSTRAINT aura_permission_rules_chat CHECK (scope <> 'chat' OR session_id IS NOT NULL)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_permission_rules_by_owner
        ON aura_permission_rules (owner_id, created_at DESC) WHERE revoked_at IS NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_permission_settings (
        owner_id     TEXT        PRIMARY KEY,
        default_mode TEXT        NOT NULL DEFAULT 'ask' CHECK (default_mode IN ('ask', 'plan', 'edits', 'auto')),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_permission_settings",
    "DROP TABLE IF EXISTS aura_permission_rules",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
