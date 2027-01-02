"""The store a chat's attached files live in (``domain/chat_files.py``, ADR-082).

Scoped by owner and chat: every method takes both, and a file under another owner or another chat
reads as missing. The per-chat limit is enforced by the store, atomically with the insert, so two
uploads racing for the last place cannot both get it.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..domain.chat_files import ChatFile

__all__ = ["ChatFileStore"]


@runtime_checkable
class ChatFileStore(Protocol):
    async def add(self, file: ChatFile, *, limit: int) -> ChatFile:
        """Store ``file``. Raises ``ChatFileLimit`` when the chat already holds ``limit``."""
        ...

    async def list_for_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        """The chat's files, oldest first."""
        ...

    async def get(self, owner_id: str, session_id: str, file_id: str) -> ChatFile | None:
        ...

    async def delete(self, owner_id: str, session_id: str, file_id: str) -> ChatFile | None:
        """Remove one file; the removed record, or ``None`` if there was none."""
        ...

    async def delete_for_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        """Remove every file of the chat (the chat was deleted); the removed records."""
        ...

    async def delete_for_owner(self, owner_id: str) -> int:
        """Remove every file the owner has in any chat (account erasure); how many."""
        ...

    async def finish_reading(self, file: ChatFile) -> ChatFile | None:
        """Write what was read into a file that is still ``reading``: its kind, status, text, notes,
        state and details. ``None`` when it is gone or another worker finished it first, so what was
        counted for it is counted once (ADR-096)."""
        ...

    async def set_knowledge_document(
        self, owner_id: str, session_id: str, file_id: str, document_id: str | None,
    ) -> ChatFile | None:
        """Record the Knowledge copy made of this file (``None`` clears it)."""
        ...
