"""tasks.project_id: a task may belong to a project (KAN-328, UX-202)

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-16

"Projects contain tasks" (F-8) had no data model: ``tasks`` carried no reference to ``projects`` in any
layer. This adds ``tasks.project_id``, nullable (the link is optional, Q-T4), pointing at ``projects(id)``.

``ON DELETE SET NULL`` mirrors ``goals.project_id``. A *delete* reaches the server as a tombstone
(``projects.deleted_at``), which never fires the foreign key, so the owner's choice when deleting a
project that has tasks (Q-T2: keep them unlinked, or delete them with it, and Undo restores either)
is made by the client as ordinary task writes. The only hard delete is the tombstone purge, and a
purged project leaves its tasks unlinked, which is the "keep" outcome.

The index serves ``list_tasks`` for one project and is ordered ``(user_id, project_id)`` because every
read is owner-scoped. Downgrade drops the index and the column, which restores 0058's schema exactly;
it discards the links, so the destructive-downgrade guard applies (a re-upgrade starts unlinked).
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0059"
down_revision: Union[str, None] = "0058"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES projects (id) ON DELETE SET NULL",
    "CREATE INDEX IF NOT EXISTS ix_tasks_user_project ON tasks (user_id, project_id)",
)
DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS ix_tasks_user_project",
    "ALTER TABLE tasks DROP COLUMN IF EXISTS project_id",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
