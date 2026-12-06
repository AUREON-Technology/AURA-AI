"""remote control: pairing keys are twelve characters (XXXX-XXXX-XXXX)

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-06

Decision D2 (docs/module-readiness/client-ui/all-clients/2026-12-06/02-*.md) restores the
twelve-character key. ``aura_remote_keys.key`` was ``CHECK (length(key) = 6)`` (0044); this widens it
to twelve. A key still pending from before the deploy is six characters and lives at most ten
minutes, so the new check accepts both lengths; a six-character key is no longer *issued*.

Downgrade deletes the (at most ten-minute-old) twelve-character rows and restores the 0044 check
exactly. Pairing keys are disposable, so nothing of value is lost.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0049"
down_revision: Union[str, None] = "0048"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 0044 declared the check inline on the column, so Postgres named it aura_remote_keys_key_check.
UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_remote_keys DROP CONSTRAINT IF EXISTS aura_remote_keys_key_check",
    "ALTER TABLE aura_remote_keys ADD CONSTRAINT aura_remote_keys_key_check CHECK (length(key) IN (6, 12))",
)
DOWNGRADE_STATEMENTS = (
    "DELETE FROM aura_remote_keys WHERE length(key) <> 6",
    "ALTER TABLE aura_remote_keys DROP CONSTRAINT IF EXISTS aura_remote_keys_key_check",
    "ALTER TABLE aura_remote_keys ADD CONSTRAINT aura_remote_keys_key_check CHECK (length(key) = 6)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
