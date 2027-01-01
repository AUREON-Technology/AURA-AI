"""a connected company belongs to a team workspace (ADR-094)

Revision ID: 0075
Revises: 0074
Create Date: 2027-01-01

Two columns on ``aura_adaptation_companies``. ``workspace_id`` names the team whose people, roles, plan
and documents the company uses; ``NULL`` (every row today) keeps the company's own email list, so
applying this changes nobody's access. ``team_access`` says who in that team may use the company:
``admins`` (its Owner and Admins) or ``everyone``.

``workspace_id`` is unique: a team has at most one company. It is **not** a foreign key, on purpose. A
team that is deleted must leave its id behind, because an id without a team opens the company to nobody;
``ON DELETE SET NULL`` would bring the old email list back to life. Deleting a team switches its company
off first (``CompanyRegistry.team_deleting``).

Additive, and the table holds a handful of rows. Downgrade drops both columns, which restores 0074's
schema exactly and returns every company to its email list.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0075"
down_revision: Union[str, None] = "0074"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_adaptation_companies ADD COLUMN IF NOT EXISTS workspace_id TEXT "
    "CONSTRAINT aura_adaptation_companies_workspace_id_key UNIQUE",
    "ALTER TABLE aura_adaptation_companies ADD COLUMN IF NOT EXISTS team_access TEXT NOT NULL DEFAULT 'admins' "
    "CONSTRAINT aura_adaptation_companies_team_access_check CHECK (team_access IN ('admins', 'everyone'))",
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_adaptation_companies DROP COLUMN IF EXISTS team_access",
    "ALTER TABLE aura_adaptation_companies DROP COLUMN IF EXISTS workspace_id",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
