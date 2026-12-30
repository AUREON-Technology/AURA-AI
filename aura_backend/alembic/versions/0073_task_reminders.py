"""tasks.remind_at and tasks.repeat_rule: a task can alert at a time, and come back (UX plan step 7, ADR-091)

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-30

``remind_at`` and ``repeat_rule`` (``daily``, ``weekly``, ``monthly``) belong to the person: a device pushes them
like any other task field. ``reminded_at`` (when the last alert was handled) and ``next_remind_at`` (a repeating
task's next alert) are the server's own; no payload may set them and they are not sent to a device
(``api/v2/sync.py``). Written by ``aura_core/adapters/postgres_task_reminders.py``.

The two partial indexes hold only what is still to be sent, so the look every 30 seconds stays small however many
old tasks an account keeps.

Additive and nullable: the previous release, still serving during the deploy, never names the columns. Downgrade
drops the indexes and the columns, which restores 0072's schema exactly; reminders and repeats are lost, so the
destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

from infrastructure.db.migration_safety import create_index_concurrently, drop_index_concurrently

revision: str = "0073"
down_revision: Union[str, None] = "0072"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS remind_at TIMESTAMPTZ",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS repeat_rule VARCHAR(16)",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS reminded_at TIMESTAMPTZ",
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS next_remind_at TIMESTAMPTZ",
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE tasks DROP COLUMN IF EXISTS next_remind_at",
    "ALTER TABLE tasks DROP COLUMN IF EXISTS reminded_at",
    "ALTER TABLE tasks DROP COLUMN IF EXISTS repeat_rule",
    "ALTER TABLE tasks DROP COLUMN IF EXISTS remind_at",
)
_LIVE = "completed_at IS NULL AND deleted_at IS NULL"


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)
    # `tasks` is large in production: build the indexes without blocking writes (KAN-256).
    create_index_concurrently(
        "ix_tasks_reminder_due", "tasks", ("remind_at",),
        where=f"remind_at IS NOT NULL AND (reminded_at IS NULL OR reminded_at < remind_at) AND {_LIVE}")
    create_index_concurrently(
        "ix_tasks_reminder_next", "tasks", ("next_remind_at",), where=f"next_remind_at IS NOT NULL AND {_LIVE}")


def downgrade() -> None:
    drop_index_concurrently("ix_tasks_reminder_next")
    drop_index_concurrently("ix_tasks_reminder_due")
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
