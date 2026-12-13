"""Postgres :class:`~aura_core.ports.skills.SkillStore`.

Reads and writes ``aura_user_skills`` and ``aura_skill_proposals``, which Alembic revision 0055
creates; the adapter issues no DDL (one schema authority, CB-20). Shares the container's
``PostgresPool``. Every statement carries the owner.

Approving is one transaction: the proposal moves from ``pending`` to ``approved`` only if it is
still pending (``UPDATE ... WHERE status = 'pending' RETURNING``), and the skill is inserted in the
same transaction, so two approvals racing for one proposal store one skill.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from ..domain.identifiers import UserId
from ..domain.skills import SkillProposal, UserSkill, new_skill_id
from .postgres_store import PostgresPool

__all__ = ["PostgresSkillStore"]

_SKILL_COLUMNS = "id, owner_id, name, description, body, source, created_at"
_PROPOSAL_COLUMNS = "id, owner_id, name, description, body, source, status, created_at, decided_at"

_LIST_SKILLS = f"SELECT {_SKILL_COLUMNS} FROM aura_user_skills WHERE owner_id = $1 ORDER BY created_at, id"
_DELETE_SKILL = "DELETE FROM aura_user_skills WHERE owner_id = $1 AND id = $2"
_INSERT_SKILL = (
    "INSERT INTO aura_user_skills (id, owner_id, name, description, body, source, created_at) "
    "VALUES ($1, $2, $3, $4, $5, $6, $7)"
)
_INSERT_PROPOSAL = (
    "INSERT INTO aura_skill_proposals (id, owner_id, name, description, body, source, status, created_at) "
    "VALUES ($1, $2, $3, $4, $5, $6, 'pending', $7) ON CONFLICT (owner_id, source) DO NOTHING"
)
_GET_PROPOSAL = f"SELECT {_PROPOSAL_COLUMNS} FROM aura_skill_proposals WHERE owner_id = $1 AND id = $2"
_FIND_PROPOSAL = f"SELECT {_PROPOSAL_COLUMNS} FROM aura_skill_proposals WHERE owner_id = $1 AND source = $2"
_LIST_PROPOSALS = (
    f"SELECT {_PROPOSAL_COLUMNS} FROM aura_skill_proposals WHERE owner_id = $1 AND status = $2 "
    "ORDER BY created_at, id"
)
_DECIDE = (
    "UPDATE aura_skill_proposals SET status = $3, decided_at = $4 "
    f"WHERE owner_id = $1 AND id = $2 AND status = 'pending' RETURNING {_PROPOSAL_COLUMNS}"
)
_DELETE_OWNER_SKILLS = "DELETE FROM aura_user_skills WHERE owner_id = $1"
_DELETE_OWNER_PROPOSALS = "DELETE FROM aura_skill_proposals WHERE owner_id = $1"


def _skill(row: Any) -> UserSkill:
    return UserSkill(
        id=str(row["id"]), owner_id=UserId(row["owner_id"]), name=row["name"],
        description=row["description"], body=row["body"], source=row["source"],
        created_at=row["created_at"],
    )


def _proposal(row: Any) -> SkillProposal:
    return SkillProposal(
        id=str(row["id"]), owner_id=UserId(row["owner_id"]), name=row["name"],
        description=row["description"], body=row["body"], source=row["source"],
        status=row["status"], created_at=row["created_at"], decided_at=row["decided_at"],
    )


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def _count(status: str) -> int:
    # asyncpg reports the command tag ("DELETE 3"); the count is its last word.
    return int(str(status).rsplit(" ", 1)[-1] or 0)


class PostgresSkillStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def _conn(self) -> Any:
        return await self._pool._get_pool()

    async def list_skills(self, owner_id: UserId) -> list[UserSkill]:
        pool = await self._conn()
        async with pool.acquire() as conn:
            return [_skill(r) for r in await conn.fetch(_LIST_SKILLS, owner_id.value)]

    async def delete_skill(self, owner_id: UserId, skill_id: str) -> bool:
        ident = _uuid(skill_id)
        if ident is None:
            return False
        pool = await self._conn()
        async with pool.acquire() as conn:
            return _count(await conn.execute(_DELETE_SKILL, owner_id.value, ident)) > 0

    async def add_proposal(self, proposal: SkillProposal) -> SkillProposal:
        pool = await self._conn()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    _INSERT_PROPOSAL, uuid.UUID(proposal.id), proposal.owner_id.value, proposal.name,
                    proposal.description, proposal.body, proposal.source, proposal.created_at,
                )
                row = await conn.fetchrow(_FIND_PROPOSAL, proposal.owner_id.value, proposal.source)
        return _proposal(row) if row is not None else proposal

    async def get_proposal(self, owner_id: UserId, proposal_id: str) -> SkillProposal | None:
        ident = _uuid(proposal_id)
        if ident is None:
            return None
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(_GET_PROPOSAL, owner_id.value, ident)
        return _proposal(row) if row is not None else None

    async def find_proposal(self, owner_id: UserId, source: str) -> SkillProposal | None:
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(_FIND_PROPOSAL, owner_id.value, source)
        return _proposal(row) if row is not None else None

    async def list_proposals(self, owner_id: UserId, *, status: str = "pending") -> list[SkillProposal]:
        pool = await self._conn()
        async with pool.acquire() as conn:
            return [_proposal(r) for r in await conn.fetch(_LIST_PROPOSALS, owner_id.value, status)]

    async def approve(self, owner_id: UserId, proposal_id: str) -> UserSkill | None:
        ident = _uuid(proposal_id)
        if ident is None:
            return None
        now = datetime.now(timezone.utc)
        pool = await self._conn()
        async with pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(_DECIDE, owner_id.value, ident, "approved", now)
                if row is None:
                    return None
                proposal = _proposal(row)
                skill = UserSkill(
                    id=new_skill_id(), owner_id=owner_id, name=proposal.name,
                    description=proposal.description, body=proposal.body, source=proposal.source,
                    created_at=now,
                )
                await conn.execute(
                    _INSERT_SKILL, uuid.UUID(skill.id), owner_id.value, skill.name, skill.description,
                    skill.body, skill.source, skill.created_at,
                )
        return skill

    async def dismiss(self, owner_id: UserId, proposal_id: str) -> bool:
        ident = _uuid(proposal_id)
        if ident is None:
            return False
        pool = await self._conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(_DECIDE, owner_id.value, ident, "dismissed", datetime.now(timezone.utc))
        return row is not None

    async def delete_for_owner(self, owner_id: UserId) -> int:
        pool = await self._conn()
        async with pool.acquire() as conn:
            async with conn.transaction():
                skills = _count(await conn.execute(_DELETE_OWNER_SKILLS, owner_id.value))
                proposals = _count(await conn.execute(_DELETE_OWNER_PROPOSALS, owner_id.value))
        return skills + proposals
