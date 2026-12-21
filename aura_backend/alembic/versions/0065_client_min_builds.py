"""minimum app build per platform, set in the console (2026-12-21)

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-21

``aura_client_min_builds``: one row per platform (android, windows, linux, macos, ios) a SuperAdmin
gave a minimum build on the console's App versions page. An installed app below it is answered
``426 client_update_required``. No row: the ``AURA_CLIENT_MIN_BUILD_<PLATFORM>`` default, else no
minimum. Operator configuration, not a person's data: ``updated_by`` is an opaque operator subject and
account erasure leaves the table alone. Written and read only by
``aura_core/adapters/postgres_client_updates.py``.

Additive: one new table, nothing else touched. Downgrade drops the table, which restores 0064's schema
exactly. It deletes the minimums, so the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0065"
down_revision: Union[str, None] = "0064"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_client_min_builds (
        platform    TEXT        PRIMARY KEY
                                CHECK (platform IN ('android', 'windows', 'linux', 'macos', 'ios')),
        min_build   INTEGER     NOT NULL CHECK (min_build >= 1),
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_by  TEXT        NOT NULL
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_client_min_builds",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
