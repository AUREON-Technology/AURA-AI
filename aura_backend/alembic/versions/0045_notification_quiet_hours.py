"""notification settings: quiet hours and a push switch

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-05

Read and written by ``aura_core/adapters/postgres_notifications.py`` (no DDL of its own, CB-20).
Five columns on ``aura_notification_settings``, all with defaults, so every existing row reads as
"quiet hours off" (22:00 to 07:00 UTC when someone switches them on without choosing). The window
is evaluated on the server in ``quiet_timezone`` (an IANA name the application validates), so a
phone in another time zone or an old app cannot defeat it.

``push_enabled`` is the one switch that stops every push and keeps the inbox (IDE backend
contract, section 6).

Downgrade drops the five columns.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0045"
down_revision: Union[str, None] = "0044"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_enabled BOOLEAN NOT NULL DEFAULT FALSE")
    op.execute(
        "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_start_minute INTEGER NOT NULL DEFAULT 1320 "
        "CHECK (quiet_start_minute BETWEEN 0 AND 1439)"
    )
    op.execute(
        "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_end_minute INTEGER NOT NULL DEFAULT 420 "
        "CHECK (quiet_end_minute BETWEEN 0 AND 1439)"
    )
    op.execute(
        "ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS quiet_timezone TEXT NOT NULL DEFAULT 'UTC' "
        "CHECK (length(quiet_timezone) BETWEEN 1 AND 64)"
    )


    op.execute("ALTER TABLE aura_notification_settings ADD COLUMN IF NOT EXISTS push_enabled BOOLEAN NOT NULL DEFAULT TRUE")


def downgrade() -> None:
    op.execute("ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS push_enabled")
    op.execute("ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_timezone")
    op.execute("ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_end_minute")
    op.execute("ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_start_minute")
    op.execute("ALTER TABLE aura_notification_settings DROP COLUMN IF EXISTS quiet_enabled")
