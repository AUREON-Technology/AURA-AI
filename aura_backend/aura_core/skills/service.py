"""The per-turn skill decision (ADR-076).

For each turn: gather the candidates (AURA's library, the person's approved skills and, on an
Engineer turn with a server workspace, the project's own skill files), let the matcher pick one,
and, when none fits and the operator listed skill sources, look there once.

What is found online is **never** used in the turn that found it. It is stored as a pending proposal
for the person to read and approve; until then nothing of it reaches a model. Approved and project
skills are data, not instructions: the kernel hands them to the turn on the fenced DATA channel,
guarded and tainting, like any other text the person did not write in this turn. Only the library,
which ships with the code, is added to the system prompt.

Nothing here runs a skill's code or fetches a file a skill mentions: a skill is its text.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Sequence

from ..domain.identifiers import UserId
from ..domain.skills import (
    MAX_SKILL_BODY_BYTES,
    Skill,
    SkillDecision,
    SkillProposal,
    new_skill_id,
)
from ..ports.skills import SkillSource, SkillStore
from .library import parse_skill
from .matcher import SkillMatcher

__all__ = ["PROJECT_SKILL_DIRS", "SkillService"]

logger = logging.getLogger(__name__)

#: Where a project keeps its own skills, inside its workspace: ``<dir>/<name>/SKILL.md``.
PROJECT_SKILL_DIRS = (".aura/skills", ".agents/skills", ".claude/skills")
_MAX_PROJECT_SKILLS = 40
#: The online search is a shortlist of index entries by folder name, then one fetch.
_SEARCH_SHORTLIST = 8
_SEARCH_TIMEOUT_S = 15.0


class SkillService:
    def __init__(
        self,
        *,
        library: Sequence[Skill],
        store: SkillStore,
        matcher: SkillMatcher,
        source: SkillSource | None = None,
        project_root_for: Callable[[str], Path | None] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._library = tuple(library)
        self._store = store
        self._matcher = matcher
        self._source = source
        self._project_root_for = project_root_for
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @property
    def enabled(self) -> bool:
        return self._matcher.mode != "off"

    @property
    def match_mode(self) -> str:
        """How turns are matched: ``model`` or ``words`` (``words`` too when only the echo test
        provider is enabled, since it has no model to ask)."""
        return self._matcher.mode

    @property
    def store(self) -> SkillStore:
        return self._store

    async def candidates(self, user_id: UserId, *, project: bool) -> list[Skill]:
        found: list[Skill] = list(self._library)
        try:
            found.extend(s.as_skill() for s in await self._store.list_skills(user_id))
        except Exception:  # noqa: BLE001 - a store outage costs this turn its approved skills only
            logger.warning("could not read approved skills", exc_info=True)
        if project and self._project_root_for is not None:
            root = self._project_root_for(str(user_id))
            if root is not None:
                found.extend(await asyncio.to_thread(read_project_skills, root))
        return found

    async def decide(self, user_id: UserId, message: str, *, project: bool = False) -> SkillDecision:
        """Which skill this turn uses, and whether a listed source was searched."""
        if not self.enabled or not message.strip():
            return SkillDecision(method="off")
        candidates = await self.candidates(user_id, project=project)
        skill, method = await self._matcher.choose(message, candidates)
        if skill is not None or self._source is None:
            return SkillDecision(skill=skill, method=method)
        try:
            proposal = await asyncio.wait_for(self._search(user_id, message), timeout=_SEARCH_TIMEOUT_S)
        except Exception:  # noqa: BLE001 - the search is best-effort; the turn goes on without it
            logger.info("skill source search failed", exc_info=True)
            proposal = None
        return SkillDecision(skill=None, method=method, searched=True, proposal=proposal)

    async def _search(self, user_id: UserId, message: str) -> SkillProposal | None:
        assert self._source is not None
        entries = await self._source.index()
        if not entries:
            return None
        # Only the folder name is known before a fetch, so that is what is matched.
        stubs = [
            Skill(id=e.source, name=e.name, description=e.name.replace("-", " "), body=e.name,
                  origin="approved", source=e.source)
            for e in entries
        ]
        shortlist = self._matcher.shortlist(message, stubs)[:_SEARCH_SHORTLIST]
        picked, _ = await self._matcher.choose(message, shortlist)
        if picked is None:
            return None
        existing = await self._store.find_proposal(user_id, picked.source)
        if existing is not None:
            # A source is proposed once: a pending one is shown again, a decided one is not.
            return existing if existing.status == "pending" else None
        text = await self._source.fetch(picked.source)
        parsed = parse_skill(text, id=picked.source, origin="approved", source=picked.source,
                             fallback_name=picked.name)
        if parsed is None:
            return None
        proposal = SkillProposal(
            id=new_skill_id(), owner_id=user_id, name=parsed.name, description=parsed.description,
            body=parsed.body, source=picked.source, status="pending", created_at=self._clock(),
        )
        return await self._store.add_proposal(proposal)


def read_project_skills(root: Path) -> list[Skill]:
    """The project's ``SKILL.md`` files under :data:`PROJECT_SKILL_DIRS`, read as text.

    Only files that resolve inside ``root`` (no link out of the workspace), at most
    :data:`_MAX_PROJECT_SKILLS`, each at most 64 KiB.
    """
    try:
        base = root.resolve()
    except (OSError, RuntimeError):
        return []
    if not base.is_dir():
        return []
    found: list[Skill] = []
    for rel in PROJECT_SKILL_DIRS:
        folder = base / rel
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*/SKILL.md")):
            if len(found) >= _MAX_PROJECT_SKILLS:
                return found
            try:
                resolved = path.resolve()
                resolved.relative_to(base)
                if not resolved.is_file() or resolved.stat().st_size > MAX_SKILL_BODY_BYTES:
                    continue
                text = resolved.read_text(encoding="utf-8", errors="replace")
            except (OSError, ValueError, RuntimeError):
                continue
            relative = str(path.relative_to(base))
            skill = parse_skill(text, id=relative, origin="project", source=relative,
                                fallback_name=path.parent.name)
            if skill is not None:
                found.append(skill)
    return found

