"""AURA's own skills: ``library/<name>/SKILL.md``, read once with the project-skill frontmatter
parser. They are repository files, reviewed like code, so their text is trusted (SYSTEM channel)."""

from __future__ import annotations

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
    tags = meta.get("metadata", {}).get("tags") or ""
    if isinstance(tags, list):
        tags = ", ".join(str(t) for t in tags)
    return Skill(
        id=id, name=name, description=description, body=body, origin=origin, source=source,
        keywords=clean_skill_text(str(tags), MAX_SKILL_DESCRIPTION_CHARS),
    )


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
