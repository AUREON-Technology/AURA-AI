"""Prompt-to-skill matching (ADR-076): AURA's skill library, the per-turn matcher, and the search of
the skill sources the operator listed."""

from .library import load_library
from .matcher import SkillMatcher, word_scores
from .service import SkillService

__all__ = ["SkillMatcher", "SkillService", "load_library", "word_scores"]
