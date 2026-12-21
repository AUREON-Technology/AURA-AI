"""AURA's own skills: ``library/<name>/SKILL.md``, read once with the project-skill frontmatter
parser. They are repository files, reviewed like code, so their text is trusted (SYSTEM channel)."""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from ..domain.skills import (
    MAX_SKILL_BODY_BYTES,
    MAX_SKILL_DESCRIPTION_CHARS,
    MAX_SKILL_NAME_CHARS,
    Skill,
    clean_skill_text,
)
from ..tools.open.skills_rules_workflows_loader import SkillsRulesWorkflowsLoader

__all__ = ["LIBRARY_DIR", "load_library", "parse_skill"]

LIBRARY_DIR = Path(__file__).resolve().parent / "library"


def parse_skill(text: str, *, id: str, origin: str, source: str = "", fallback_name: str = "") -> Skill | None:
    """A :class:`Skill` from a ``SKILL.md``'s text, or ``None`` when it has no body."""
    meta = SkillsRulesWorkflowsLoader.parse_skill_yaml_frontmatter(text[:MAX_SKILL_BODY_BYTES])
    body = clean_skill_text(str(meta.get("body") or ""), MAX_SKILL_BODY_BYTES)
    if not body:
        return None
    name = clean_skill_text(str(meta.get("name") or fallback_name or id), MAX_SKILL_NAME_CHARS) or id
    description = clean_skill_text(str(meta.get("description") or ""), MAX_SKILL_DESCRIPTION_CHARS)
    fields = meta.get("metadata", {}) or {}
    keywords = ", ".join(t for t in (_joined(fields.get("tags")), _joined(fields.get("tags_ar"))) if t)
    skill = Skill(
        id=id, name=name, description=description, body=body, origin=origin, source=source,
        keywords=clean_skill_text(keywords, MAX_SKILL_DESCRIPTION_CHARS),
    )
    if origin != "library":
        # Only AURA's own skills may scope themselves to agents, a group or Arabic text: a
        # project's or an approved skill's frontmatter is data, never a routing instruction.
        return skill
    agents = tuple(a for a in (clean_skill_text(x, 64) for x in _items(fields.get("agents"))) if a)
    return replace(
        skill,
        agents=tuple(dict.fromkeys(agents)),
        group=clean_skill_text(str(fields.get("group") or ""), 32).lower(),
        name_ar=clean_skill_text(str(fields.get("name_ar") or ""), MAX_SKILL_NAME_CHARS),
        description_ar=clean_skill_text(str(fields.get("description_ar") or ""), MAX_SKILL_DESCRIPTION_CHARS),
    )


def _items(value: object) -> list[str]:
    """A frontmatter list (``[a, b]``, ``- a`` lines) or a comma-separated string, as strings."""
    if isinstance(value, list):
        return [str(v) for v in value]
    return [part for part in str(value or "").split(",")]


def _joined(value: object) -> str:
    return ", ".join(p.strip() for p in _items(value) if p.strip())


@lru_cache(maxsize=1)
def load_library(directory: str = str(LIBRARY_DIR)) -> tuple[Skill, ...]:
    """Every library skill, sorted by id. A folder without a readable ``SKILL.md`` is skipped."""
    skills: list[Skill] = []
    root = Path(directory)
    for folder in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else ():
        path = folder / "SKILL.md"
        if not path.is_file():
            continue
        skill = parse_skill(
            path.read_text(encoding="utf-8"), id=folder.name, origin="library",
            source=f"library/{folder.name}",
        )
        if skill is not None:
            skills.append(skill)
    return tuple(skills)
