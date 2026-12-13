"""Where a person's approved skills and pending proposals live, and where skills are looked for
online (ADR-076).

:class:`SkillStore` is owner-scoped by construction, like ``CustomAgentStore``: an id that exists
under another owner is indistinguishable from one that does not exist.

:class:`SkillSource` reads the sources the operator listed (``AURA_SKILL_SOURCES``) and nothing else.
It lists skill files by path and fetches the text of one ``SKILL.md`` at a time. It never fetches
any other file a skill mentions, and nothing it returns is run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..domain.identifiers import UserId
from ..domain.skills import SkillProposal, UserSkill

__all__ = ["SkillSource", "SkillSourceEntry", "SkillStore"]


@runtime_checkable
class SkillStore(Protocol):
    async def list_skills(self, owner_id: UserId) -> list[UserSkill]:
        """The owner's approved skills, oldest first."""
        ...

    async def delete_skill(self, owner_id: UserId, skill_id: str) -> bool:
        ...

    async def add_proposal(self, proposal: SkillProposal) -> SkillProposal:
        """Store a pending proposal. If the owner already has one from the same ``source``, that one
        is returned unchanged instead (a source is proposed once, whatever its status)."""
        ...

    async def get_proposal(self, owner_id: UserId, proposal_id: str) -> SkillProposal | None:
        ...

    async def find_proposal(self, owner_id: UserId, source: str) -> SkillProposal | None:
        """The owner's proposal from ``source``, whatever its status."""
        ...

    async def list_proposals(self, owner_id: UserId, *, status: str = "pending") -> list[SkillProposal]:
        ...

    async def approve(self, owner_id: UserId, proposal_id: str) -> UserSkill | None:
        """Mark a pending proposal approved and store its skill, in one step. ``None`` when the owner
        has no pending proposal with that id."""
        ...

    async def dismiss(self, owner_id: UserId, proposal_id: str) -> bool:
        """Mark a pending proposal dismissed. ``False`` when there is none."""
        ...

    async def delete_for_owner(self, owner_id: UserId) -> int:
        """Remove the owner's skills and proposals (account erasure); returns how many."""
        ...


@dataclass(frozen=True, slots=True)
class SkillSourceEntry:
    """One ``SKILL.md`` in a listed source: ``source`` is ``owner/repo/path/SKILL.md`` and ``name``
    is its folder's name, the only thing known about it before it is fetched."""

    source: str
    name: str
    size: int = 0


@runtime_checkable
class SkillSource(Protocol):
    async def index(self) -> list[SkillSourceEntry]:
        """Every ``SKILL.md`` in the listed sources (cached by the adapter)."""
        ...

    async def fetch(self, source: str) -> str:
        """The text of one ``SKILL.md`` from :meth:`index`. Raises ``ValueError`` for a source that
        is not in the index or a file over the size cap."""
        ...
