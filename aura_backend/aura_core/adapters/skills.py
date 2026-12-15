"""In-memory :class:`~aura_core.ports.skills.SkillStore` (tests and the ``memory`` backend)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timezone

from ..domain.identifiers import UserId
from ..domain.skills import SkillProposal, UserSkill, new_skill_id

__all__ = ["InMemorySkillStore"]


class InMemorySkillStore:
    def __init__(self) -> None:
        self._skills: dict[str, UserSkill] = {}
        self._proposals: dict[str, SkillProposal] = {}
        self._lock = asyncio.Lock()

    async def list_skills(self, owner_id: UserId) -> list[UserSkill]:
        mine = [s for s in self._skills.values() if s.owner_id == owner_id]
        return sorted(mine, key=lambda s: (s.created_at, s.id))

    async def delete_skill(self, owner_id: UserId, skill_id: str) -> bool:
        async with self._lock:
            skill = self._skills.get(skill_id)
            if skill is None or skill.owner_id != owner_id:
                return False
            del self._skills[skill_id]
            return True

    async def add_proposal(self, proposal: SkillProposal) -> SkillProposal:
        async with self._lock:
            existing = self._find(proposal.owner_id, proposal.source)
            if existing is not None:
                return existing
            self._proposals[proposal.id] = proposal
            return proposal

    def _find(self, owner_id: UserId, source: str) -> SkillProposal | None:
        return next(
            (p for p in self._proposals.values() if p.owner_id == owner_id and p.source == source), None
        )

    async def get_proposal(self, owner_id: UserId, proposal_id: str) -> SkillProposal | None:
        proposal = self._proposals.get(proposal_id)
        return proposal if proposal is not None and proposal.owner_id == owner_id else None

    async def find_proposal(self, owner_id: UserId, source: str) -> SkillProposal | None:
        return self._find(owner_id, source)

    async def list_proposals(self, owner_id: UserId, *, status: str = "pending") -> list[SkillProposal]:
        mine = [p for p in self._proposals.values() if p.owner_id == owner_id and p.status == status]
        return sorted(mine, key=lambda p: (p.created_at, p.id))

    async def approve(self, owner_id: UserId, proposal_id: str) -> UserSkill | None:
        async with self._lock:
            proposal = await self.get_proposal(owner_id, proposal_id)
            if proposal is None or proposal.status != "pending":
                return None
            now = datetime.now(timezone.utc)
            self._proposals[proposal_id] = replace(proposal, status="approved", decided_at=now)
            skill = UserSkill(
                id=new_skill_id(), owner_id=owner_id, name=proposal.name,
                description=proposal.description, body=proposal.body, source=proposal.source,
                created_at=now,
            )
            self._skills[skill.id] = skill
            return skill

    async def dismiss(self, owner_id: UserId, proposal_id: str) -> bool:
        async with self._lock:
            proposal = await self.get_proposal(owner_id, proposal_id)
            if proposal is None or proposal.status != "pending":
                return False
            self._proposals[proposal_id] = replace(
                proposal, status="dismissed", decided_at=datetime.now(timezone.utc)
            )
            return True

    async def delete_for_owner(self, owner_id: UserId) -> int:
        async with self._lock:
            skills = [k for k, s in self._skills.items() if s.owner_id == owner_id]
            proposals = [k for k, p in self._proposals.items() if p.owner_id == owner_id]
            for key in skills:
                del self._skills[key]
            for key in proposals:
                del self._proposals[key]
            return len(skills) + len(proposals)
