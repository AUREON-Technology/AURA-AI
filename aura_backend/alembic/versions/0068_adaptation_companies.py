"""adaptation companies and their members (ADR-019 amended: many companies per install)

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-22

``aura_adaptation_companies``: one row per company, a blueprint project addressed by name in
``/api/v3/blueprint/<company>/...``. ``id`` is that name and is the ``project_id`` every other
Track AP table already carries, so no existing table changes shape. ``state`` is ``active``,
``disabled`` or ``legacy`` (the pre-companies project, ``p0``, which keeps its old tool and agent
names).

``aura_adaptation_company_members``: who may use a company's agents and tools. A member is a
verified email, stored lower-cased; membership grants the company's capability on that company's
routes only. Rows go with their company (``ON DELETE CASCADE``).

An install that already had a project (connectors or a twin) gets one ``legacy`` company row for
``p0`` so it keeps serving with no change. A fresh install gets none.

Both tables are platform data with no owner column (``created_by`` and ``added_by`` are operator
subjects; a member row names an email an operator typed). Read and written only by
``aura_core/adapters/postgres_companies.py``.

Additive. Downgrade drops both tables, which restores 0067's schema exactly.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0068"
down_revision: Union[str, None] = "0067"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_adaptation_companies (
        id          TEXT        PRIMARY KEY,
        name        TEXT        NOT NULL,
        state       TEXT        NOT NULL CHECK (state IN ('active', 'disabled', 'legacy')),
        created_by  TEXT        NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_adaptation_company_members (
        company_id  TEXT        NOT NULL REFERENCES aura_adaptation_companies (id) ON DELETE CASCADE,
        email       TEXT        NOT NULL CHECK (email = lower(email)),
        added_by    TEXT        NOT NULL,
        added_at    TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (company_id, email)
    )
    """,
    # The pre-companies project keeps serving: one legacy row, only where there is something to serve.
    """
    INSERT INTO aura_adaptation_companies (id, name, state, created_by, created_at)
    SELECT 'p0', 'Connected system', 'legacy', 'migration', now()
    WHERE EXISTS (SELECT 1 FROM aura_connectors) OR EXISTS (SELECT 1 FROM aura_adaptation_twin_versions)
    ON CONFLICT (id) DO NOTHING
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_adaptation_company_members",
    "DROP TABLE IF EXISTS aura_adaptation_companies",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
