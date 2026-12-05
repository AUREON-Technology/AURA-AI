"""engineer run detail (path, line counts, diff, output blocks) and notification quiet hours

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-05

Both are additive columns with defaults, so every existing row stays valid and an older gateway
worker that does not know them keeps working during a rolling deploy:

* ``aura_engineer_runs``: ``path``, ``added``, ``removed``, ``diff``, ``blocks`` (structured command /
  test / diff output for the phone; ``sandbox_transcript`` is unchanged).
* ``aura_notification_settings``: ``push_enabled`` and the quiet-hours window (``quiet_*``).

Downgrade drops the columns again, restoring 0044's schema exactly.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0045"
down_revision: Union[str, None] = "0044"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS path TEXT",
    "ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS added INTEGER",
    "ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS removed INTEGER",
    "ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS diff TEXT",
    "ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS blocks JSONB",
    "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS push_enabled BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_start TEXT",
    "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_end TEXT",
    "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_timezone TEXT",
)

DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_timezone",
    "ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_end",
    "ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_start",
    "ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_enabled",
    "ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS push_enabled",
    "ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS blocks",
    "ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS diff",
    "ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS removed",
    "ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS added",
    "ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS path",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
