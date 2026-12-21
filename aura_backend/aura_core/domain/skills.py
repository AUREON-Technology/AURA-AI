"""Skills: written guidance a turn can follow, matched to the prompt before it runs (ADR-076).

A skill is text, never code. Three origins:

* ``library`` -- AURA's own skills, shipped in the repository (``aura_core/skills/library``) and
  reviewed like any code. Their text joins the system prompt.
* ``project`` -- a project's own skill files (``.aura/skills``, ``.claude/skills``, ...) in an
  Engineer workspace on the server. Project documents: they go in on the DATA channel, fenced.
* ``approved`` -- a skill found in a source the operator listed (``AURA_SKILL_SOURCES``) and
  approved by the person. Also DATA, fenced: an approval says "use this", not "trust this as me".

A :class:`SkillProposal` is a skill found online that waits for the person's yes. Nothing pending
is ever used.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime

from .identifiers import UserId

__all__ = [
    "MAX_SKILL_BODY_BYTES",
    "MAX_SKILL_DESCRIPTION_CHARS",
    "MAX_SKILL_NAME_CHARS",
    "PROPOSAL_STATUSES",
    "SKILL_ORIGINS",
    "Skill",
    "SkillDecision",
    "SkillProposal",
    "UserSkill",
    "clean_skill_text",
    "is_skill_id",
    "new_skill_id",
]

SKILL_ORIGINS = ("library", "project", "approved")
PROPOSAL_STATUSES = ("pending", "approved", "dismissed")

#: The cap on a skill's text, fetched or stored. A skill is guidance, not a manual.
MAX_SKILL_BODY_BYTES = 64 * 1024
MAX_SKILL_NAME_CHARS = 80
MAX_SKILL_DESCRIPTION_CHARS = 500
#: Where a skill came from (``owner/repo/path/SKILL.md``), as stored and shown.
MAX_SKILL_SOURCE_CHARS = 300

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩]")


def clean_skill_text(text: str, limit: int) -> str:
    """NFKC, no control or bidi characters, trimmed and cut to ``limit`` characters."""
    cleaned = _CONTROL.sub("", unicodedata.normalize("NFKC", str(text or ""))).strip()
    return cleaned[:limit]


def new_skill_id() -> str:
    return str(uuid.uuid4())


def is_skill_id(value: str) -> bool:
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


@dataclass(frozen=True, slots=True)
class Skill:
    """One skill a turn can use. ``id`` is the library folder name, the project file's path, or the
    approved skill's uuid; ``source`` says where its text came from."""

    id: str
    name: str
    description: str
    body: str
    origin: str
    source: str = ""
    #: Extra words for the word match (a library skill's ``tags`` and ``tags_ar``); never shown.
    keywords: str = ""
    #: The agents (base persona ids) whose turns may match this skill; empty means any agent.
    #: Only library skills set it (their ``agents`` frontmatter).
    agents: tuple[str, ...] = ()
    #: The library's browsing group (``everyday``, ``research``, ``code`` ...); empty for others.
    group: str = ""
    #: The Arabic name and description shown in the Arabic app; empty when there is none.
    name_ar: str = ""
    description_ar: str = ""

    def __post_init__(self) -> None:
        if self.origin not in SKILL_ORIGINS:
            raise ValueError(f"skill origin must be one of {SKILL_ORIGINS}")

    def fits_agent(self, agent_id: str | None) -> bool:
        """Whether a turn on ``agent_id`` may use this skill. A skill that names no agents fits
        every turn, and so does a turn with no resolved agent (no registry configured)."""
        return not self.agents or not agent_id or agent_id in self.agents

    @property
    def trusted(self) -> bool:
        """Only the library's skills are repository code; the others are data."""
        return self.origin == "library"

    def summary(self) -> dict[str, str]:
        out = {"id": self.id, "name": self.name, "origin": self.origin}
        if self.name_ar:
            out["name_ar"] = self.name_ar
        return out


@dataclass(frozen=True, slots=True)
class UserSkill:
    """A skill the person approved, stored under their id."""

    id: str
    owner_id: UserId
    name: str
    description: str
    body: str
    source: str
    created_at: datetime

    def as_skill(self) -> Skill:
        return Skill(
            id=self.id, name=self.name, description=self.description, body=self.body,
            origin="approved", source=self.source,
        )

    def as_dict(self) -> dict[str, str]:
        return {
            "id": self.id, "name": self.name, "description": self.description, "source": self.source,
            "origin": "approved", "created_at": self.created_at.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class SkillProposal:
    """A skill found in a listed source, waiting for the person's approval."""

    id: str
    owner_id: UserId
    name: str
    description: str
    body: str
    source: str
    status: str
    created_at: datetime
    decided_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.status not in PROPOSAL_STATUSES:
            raise ValueError(f"proposal status must be one of {PROPOSAL_STATUSES}")

    def as_dict(self, *, preview_chars: int = 600) -> dict[str, object]:
        """What the person sees: the name, where it came from, and the start of its text. The full
        text is ``body``, sent so the app can show all of it before the person approves."""
        return {
            "id": self.id, "name": self.name, "description": self.description, "source": self.source,
            "status": self.status, "preview": self.body[:preview_chars], "body": self.body,
            "created_at": self.created_at.isoformat(),
        }


@dataclass(frozen=True, slots=True)
class SkillDecision:
    """What the matcher decided for one turn.

    ``method`` is ``model``, ``words`` (the configured mode), ``words_fallback`` (the model call
    timed out or answered something unreadable), ``picked`` (the person chose the skill for this
    message), ``off``, or ``error`` (the decision itself failed, and the turn went on without a
    skill). ``searched`` is true when the listed
    sources were looked at; ``proposal`` is what was found there, waiting for approval.
    """

    skill: Skill | None = None
    method: str = "off"
    searched: bool = False
    proposal: SkillProposal | None = None
