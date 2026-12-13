"""which Google Play purchase holds the period: aura_subscriptions.store_purchase_ref (INT-050)

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-11

A void, refund, expiry or cancellation of an older Google Play purchase -- one a newer purchase
replaced (``linkedPurchaseToken``) -- ended the workspace's current period, because the staleness
check was Apple-only (module-readiness review 2026-12-11, F-13). ``store_purchase_ref`` is the
SHA-256 (hex) of the purchase token that holds the period, set by ``StoreBillingService`` on
activation; an event about any other purchase is stale. A hash, not the token: it is only compared,
and a Play purchase token is a credential for the Play API.

NULL for every existing row and for other providers. A Google subscription with NULL keeps the old
behaviour until its next renewal sets the column.

Downgrade drops the column, which restores 0053's schema exactly.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0054"
down_revision: Union[str, None] = "0053"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_subscriptions ADD COLUMN IF NOT EXISTS store_purchase_ref TEXT",
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_subscriptions DROP COLUMN IF EXISTS store_purchase_ref",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
