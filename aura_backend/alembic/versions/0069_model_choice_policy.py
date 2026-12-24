"""the model picker's price line and hidden models, set in the console (2026-12-24)

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-24

``aura_model_choice_policy``: one row, written when a SuperAdmin changes the console's Chat models page.
``max_input_usd_per_m`` / ``max_output_usd_per_m``: a model that costs more than either, in USD per
million tokens, is not on offer; NULL follows ``AURA_PICKER_MAX_*_USD_PER_M``. ``hidden``: provider slots
hidden by hand. No row: the deployment's settings and nothing hidden. Operator configuration, not a
person's data: ``updated_by`` is an opaque operator subject and account erasure leaves the table alone.
Written and read only by ``aura_core/adapters/postgres_model_choices.py``.

Additive: one new table, nothing else touched. Downgrade drops the table, which restores 0068's schema
exactly. It deletes the line, so the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0069"
down_revision: Union[str, None] = "0068"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_model_choice_policy (
        id                    SMALLINT         PRIMARY KEY CHECK (id = 1),
        max_input_usd_per_m   DOUBLE PRECISION CHECK (max_input_usd_per_m >= 0),
        max_output_usd_per_m  DOUBLE PRECISION CHECK (max_output_usd_per_m >= 0),
        hidden                TEXT[]           NOT NULL DEFAULT '{}',
        updated_at            TIMESTAMPTZ      NOT NULL DEFAULT now(),
        updated_by            TEXT             NOT NULL
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_model_choice_policy",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
