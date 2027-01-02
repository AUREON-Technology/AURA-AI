"""what a chat file is and how far its reading got (ADR-095)

Revision ID: 0076
Revises: 0075
Create Date: 2027-01-02

Two columns on ``aura_chat_files``:

* ``state``: ``ready`` (read as far as it will be), ``reading`` (the file reader service is still at
  it) or ``failed`` (it could not finish; the person can try again). Every row there is today was
  read before it was stored, so it is ``ready``.
* ``details``: the type in words, why something was not read and the counts that apply, for a client
  to word in the person's language. Empty for rows written before this.

Additive, and the code before it neither reads nor writes them, so the two can be live together.
Downgrade drops both columns. That loses which files are still being read and the details of the
others, never a file's text, so the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0076"
down_revision: Union[str, None] = "0075"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_chat_files ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'ready' "
    "CONSTRAINT ck_aura_chat_files_state CHECK (state IN ('ready', 'reading', 'failed'))",
    "ALTER TABLE aura_chat_files ADD COLUMN IF NOT EXISTS details JSONB NOT NULL DEFAULT '{}'::jsonb",
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_chat_files DROP COLUMN IF EXISTS details",
    "ALTER TABLE aura_chat_files DROP COLUMN IF EXISTS state",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
