"""messages: the parent ``conversations`` row appears when a message needs it

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-06

Revision 0052 added ``messages_conversation_fkey`` (``messages (user_id, conversation_id)`` ->
``conversations (user_id, conversation_key)``, ``ON DELETE RESTRICT``) and backfilled parents only for the
messages that existed at that moment. But a chat is not a row: it is the ``conversation_id`` its messages share,
and the ``conversations`` row exists only once someone sets a title, pins or archives it
(``infrastructure/db/models.py::Conversation``, ``api/chats.py``). Clients also sync ``messages`` and
``conversations`` as separate models, so a message can arrive first. With the key alone every such write was
refused; on a real PostgreSQL that failed 37 tests in ``test_chats_postgres``, ``test_messages_postgres`` and
``test_sync_postgres``.

This revision keeps the key and adds a ``BEFORE INSERT OR UPDATE OF conversation_id, user_id`` trigger on
``messages`` that creates the parent row (id, owner, key; every other column takes its default) when it is not
there yet. It is in the database, not the write paths, so a gateway that still inserts messages directly keeps
working during a rolling deploy. A row that already exists is never touched (a title or pin set before the first
message survives, and a soft-deleted chat is not revived). The owner is not checked here: ``conversations.user_id``
still has its own foreign key to ``users``, so a made-up user id is still refused.

Effect to be aware of: a chat whose first message arrives by sync now has a server-made ``conversations`` row with
no title, not pinned, not archived. That is what the chat list already treats a missing row as, and the row travels
to other devices through the ``conversations`` sync model like any other.

Downgrade drops the trigger and its function and restores the 0054 schema exactly. Nothing is deleted: the
parent rows the trigger made stay, and the key from 0052 is still valid for them.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0055"
down_revision: Union[str, None] = "0054"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE OR REPLACE FUNCTION aura_messages_ensure_conversation() RETURNS trigger AS $$
    BEGIN
        -- The common case (the chat already has its row) costs one index lookup and writes nothing.
        IF NOT EXISTS (
            SELECT 1 FROM conversations c
            WHERE c.user_id = NEW.user_id AND c.conversation_key = NEW.conversation_id
        ) THEN
            INSERT INTO conversations (id, user_id, conversation_key)
            VALUES (gen_random_uuid(), NEW.user_id, NEW.conversation_id)
            ON CONFLICT (user_id, conversation_key) DO NOTHING;
        END IF;
        RETURN NEW;
    END
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS aura_messages_ensure_conversation ON messages",
    """
    CREATE TRIGGER aura_messages_ensure_conversation
    BEFORE INSERT OR UPDATE OF conversation_id, user_id ON messages
    FOR EACH ROW EXECUTE FUNCTION aura_messages_ensure_conversation()
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # The statements are inline so the global downgrade guard (KAN-80) reads them: it classifies a
    # revision from the source of downgrade() itself and cannot see a module-level constant.
    statements = (
        "DROP TRIGGER IF EXISTS aura_messages_ensure_conversation ON messages",
        "DROP FUNCTION IF EXISTS aura_messages_ensure_conversation()",
    )
    for statement in statements:
        op.execute(statement)
