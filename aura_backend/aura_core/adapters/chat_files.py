"""In-memory :class:`~aura_core.ports.chat_files.ChatFileStore`.

The real substrate for tests and a single-process local run; production uses
``postgres_chat_files.py``. Both keep the same rules: owner and chat scoping, oldest first, and the
per-chat limit checked at write.
"""

from __future__ import annotations

from dataclasses import replace

from ..domain.chat_files import STATE_READING, ChatFile, ChatFileLimit

__all__ = ["InMemoryChatFileStore"]


class InMemoryChatFileStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, str], ChatFile] = {}
        self._seq: dict[tuple[str, str, str], int] = {}
        self._next = 0

    def _in_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        keys = [k for k in self._rows if k[0] == owner_id and k[1] == session_id]
        return [self._rows[k] for k in sorted(keys, key=lambda k: self._seq[k])]

    async def add(self, file: ChatFile, *, limit: int) -> ChatFile:
        if len(self._in_session(file.owner_id, file.session_id)) >= limit:
            raise ChatFileLimit(limit)
        key = (file.owner_id, file.session_id, file.id)
        self._rows[key] = file
        self._next += 1
        self._seq[key] = self._next
        return file

    async def list_for_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        return self._in_session(owner_id, session_id)

    async def get(self, owner_id: str, session_id: str, file_id: str) -> ChatFile | None:
        return self._rows.get((owner_id, session_id, file_id))

    async def delete(self, owner_id: str, session_id: str, file_id: str) -> ChatFile | None:
        key = (owner_id, session_id, file_id)
        self._seq.pop(key, None)
        return self._rows.pop(key, None)

    async def delete_for_session(self, owner_id: str, session_id: str) -> list[ChatFile]:
        removed = self._in_session(owner_id, session_id)
        for file in removed:
            key = (owner_id, session_id, file.id)
            self._rows.pop(key, None)
            self._seq.pop(key, None)
        return removed

    async def delete_for_owner(self, owner_id: str) -> int:
        keys = [k for k in self._rows if k[0] == owner_id]
        for key in keys:
            self._rows.pop(key, None)
            self._seq.pop(key, None)
        return len(keys)

    async def finish_reading(self, file: ChatFile) -> ChatFile | None:
        key = (file.owner_id, file.session_id, file.id)
        held = self._rows.get(key)
        if held is None or held.state != STATE_READING:
            return None
        self._rows[key] = replace(held, kind=file.kind, status=file.status, text=file.text, notes=file.notes,
                                  state=file.state, details=dict(file.details))
        return self._rows[key]

    async def set_knowledge_document(
        self, owner_id: str, session_id: str, file_id: str, document_id: str | None,
    ) -> ChatFile | None:
        key = (owner_id, session_id, file_id)
        found = self._rows.get(key)
        if found is None:
            return None
        updated = replace(found, knowledge_document_id=document_id)
        self._rows[key] = updated
        return updated
