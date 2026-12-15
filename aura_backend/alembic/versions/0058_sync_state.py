"""aura_sync_state: the tombstone purge watermark for /api/v3/sync (KAN-230)

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-15

A delete reaches other devices as a tombstone row, and tombstones were kept forever (nothing pruned
``deleted_at``). Pruning them is only safe if a device that was offline across the prune cannot
conclude "nothing was deleted": its next incremental pull would not return the purged tombstone, so
the row would stay on that device for good. ``aura_sync_state`` stores the one number that makes the
prune safe: ``tombstone_watermark``, the highest ``sync_txid`` of any tombstone ever purged. A pull
whose cursor is at or below it may have missed a delete, so the server answers
``resync_required`` and the device rebuilds from a full pull.

One row per key, so a later sync-wide value has a home without another table. Downgrade drops it,
which restores 0057's schema exactly; it deletes the watermark, so the destructive-downgrade guard
applies (and a re-upgrade starts with no watermark, which is the state before any purge).
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0058"
down_revision: Union[str, None] = "0057"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_sync_state (
        key         TEXT        PRIMARY KEY,
        value       BIGINT      NOT NULL,
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_sync_state",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
