"""knowledge source licence override by a Super Admin (ADR-078)

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-13

0032 gave every knowledge source a licence status of ``approved``, ``restricted`` or ``unknown``,
and the refresh only fetches a global source that is ``approved`` with a licence on the allow-list
(owner decision D-001). The owner asked (2026-12-13) that the Super Admin can add any source by
force, skipping those checks, with each forced add traceable. This revision:

* allows a fourth status, ``overridden``: a Super Admin force-added the source past the checks;
* adds ``license_override``, a JSONB record of the latest forced add: who, when, the reason
  given and which checks were skipped. NULL for every existing row.

Nothing is rewritten on upgrade. On downgrade, ``overridden`` rows go back to ``unknown``, which
the old code treats as *not permitted*: a forced source stops being fetched, which is the safe
direction. The audit log keeps every forced add either way (``admin.source.force``).
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0057"
down_revision: Union[str, None] = "0056"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 0032 declared the CHECK inline on ADD COLUMN, so Postgres named it after table and column.
_CHECK = "aura_knowledge_sources_license_status_check"

UPGRADE_STATEMENTS = (
    f"ALTER TABLE aura_knowledge_sources DROP CONSTRAINT IF EXISTS {_CHECK}",
    f"""
    ALTER TABLE aura_knowledge_sources ADD CONSTRAINT {_CHECK}
        CHECK (license_status IN ('approved', 'restricted', 'unknown', 'overridden'))
    """,
    "ALTER TABLE aura_knowledge_sources ADD COLUMN IF NOT EXISTS license_override JSONB",
)

DOWNGRADE_STATEMENTS = (
    "UPDATE aura_knowledge_sources SET license_status = 'unknown' WHERE license_status = 'overridden'",
    "ALTER TABLE aura_knowledge_sources DROP COLUMN IF EXISTS license_override",
    f"ALTER TABLE aura_knowledge_sources DROP CONSTRAINT IF EXISTS {_CHECK}",
    f"""
    ALTER TABLE aura_knowledge_sources ADD CONSTRAINT {_CHECK}
        CHECK (license_status IN ('approved', 'restricted', 'unknown'))
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
