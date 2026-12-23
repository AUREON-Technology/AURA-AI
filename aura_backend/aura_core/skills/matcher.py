"""Which skill fits a prompt (ADR-076).

Two passes:

1. **Shortlist** by word overlap, with the same scoring the project-skill loader uses: up to eight
   candidates, the best first, padded with the rest when fewer score at all, so a small set is seen
   whole by the model.
2. **One short model call**: the prompt and each candidate's name and description; the model
   answers a number, or 0 for none. A few output tokens and a hard timeout, so it finishes even on a
   CPU model. On a timeout, a failure or an answer that is not one of the numbers, the word match
   decides instead (``words_fallback``), and the step says so.

The call is made inside the turn's data scope (ADR-030), so it reaches only providers the turn
itself may use. The prompt holds the person's own message and the candidates' names and
descriptions; no skill text, no history, no retrieved content.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Sequence

from ..domain.llm import CompletionRequest, SamplingParams
from ..domain.messages import Conversation, Message
from ..domain.skills import Skill
from ..llm.router import generation_purpose
from ..tools.open.skills_rules_workflows_loader import SkillsRulesWorkflowsLoader

__all__ = ["MATCH_MODES", "SkillMatcher", "word_scores"]

logger = logging.getLogger(__name__)

MATCH_MODES = ("model", "words", "off")
#: Twelve since the library grew to 32 skills (2026-12-21): with eight, a request near several
#: skills could leave the right one off the list the model sees. The model call still lists only
#: names and one-line descriptions, so it stays a few hundred input tokens.
SHORTLIST = 12
#: Words too common to count as a match on their own. A library name like "Writing and editing"
#: must not be picked for any request that says "and".
_STOP_WORDS = frozenset({
    "and", "the", "for", "with", "your", "you", "from", "into", "that", "this", "one", "out",
    "how", "what", "are", "was", "has", "have", "its", "not", "but", "can", "all", "any",
    # Verbs nearly every request uses: "write me a poem" is not a request to write tests.
    "write", "writing", "make", "help", "need", "please", "about",
})
#: The word score a skill needs to be picked without the model: a word of its name, or a tag, plus
#: a word of its description. One shared word of description alone is too weak.
WORD_THRESHOLD = 0.4
_MAX_PROMPT_CHARS = 2000

_SYSTEM = (
    "You choose which one skill, if any, fits a user's request. A skill is a written method for a "
    "kind of task. Pick a skill only when the request is clearly that kind of task. Answer with the "
    "skill's number and nothing else, or 0 when none fits."
)
_NUMBER = re.compile(r"\b(\d{1,2})\b")


def word_scores(message: str, candidates: Sequence[Skill]) -> list[tuple[Skill, float]]:
    """Every candidate with its word-overlap score, best first (ties keep the given order)."""
    rows = [
        {"name": _content_words(f"{s.name} {s.name_ar}"),
         "description": _content_words(f"{s.description} {s.description_ar}"),
         "tags": s.keywords, "_index": i}
        for i, s in enumerate(candidates)
    ]
    scored = {
        int(row["_index"]): float(row.get("relevance_score") or 0.0)
        for row in SkillsRulesWorkflowsLoader.match_skills_for_task(rows, message, threshold=0.0)
    }
    ranked = [(skill, scored.get(i, 0.0)) for i, skill in enumerate(candidates)]
    return sorted(ranked, key=lambda pair: -pair[1])


class SkillMatcher:
    def __init__(
        self,
        router: Any,
        *,
        mode: str = "model",
        timeout_s: float = 6.0,
        shortlist: int = SHORTLIST,
    ) -> None:
        if mode not in MATCH_MODES:
            raise ValueError(f"skill match mode must be one of {MATCH_MODES}")
        self._router = router
        self.mode = mode
        self._timeout_s = timeout_s
        self._shortlist = shortlist

    def by_words(self, message: str, candidates: Sequence[Skill]) -> Skill | None:
        ranked = word_scores(message, candidates)
        if ranked and ranked[0][1] >= WORD_THRESHOLD:
            return ranked[0][0]
        return None

    def shortlist(self, message: str, candidates: Sequence[Skill]) -> list[Skill]:
        return [skill for skill, _ in word_scores(message, candidates)[: self._shortlist]]

    async def choose(self, message: str, candidates: Sequence[Skill]) -> tuple[Skill | None, str]:
        """The skill that fits ``message`` (or ``None``) and how it was decided."""
        if self.mode == "off" or not candidates or not message.strip():
            return None, self.mode if self.mode == "off" else "words"
        if self.mode == "words" or self._router is None:
            return self.by_words(message, candidates), "words"
        shortlist = self.shortlist(message, candidates)
        try:
            answer = await asyncio.wait_for(self._ask(message, shortlist), timeout=self._timeout_s + 1.0)
        except Exception:  # noqa: BLE001 - any failure falls back to the word match, said in the step
            logger.info("skill match model call failed; using the word match", exc_info=True)
            return self.by_words(message, candidates), "words_fallback"
        picked = _parse(answer, len(shortlist))
        if picked is None:
            return self.by_words(message, candidates), "words_fallback"
        return (shortlist[picked - 1] if picked else None), "model"

    async def _ask(self, message: str, shortlist: Sequence[Skill]) -> str:
        listing = "\n".join(
            f"{i}. {_listing_name(skill)}: {skill.description or skill.name}"
            for i, skill in enumerate(shortlist, 1)
        )
        prompt = (
            f"Request:\n{message.strip()[:_MAX_PROMPT_CHARS]}\n\nSkills:\n{listing}\n\n"
            "Answer with one number (0 for none)."
        )
        with generation_purpose("skill_match"):
            response = await self._router.complete(
                CompletionRequest(
                    conversation=Conversation.of([Message.system(_SYSTEM), Message.user(prompt)]),
                    sampling=SamplingParams(temperature=0.0, max_output_tokens=40),
                    timeout_s=self._timeout_s,
                )
            )
        return response.text or ""


def _content_words(text: str) -> str:
    """``text`` without :data:`_STOP_WORDS`, for the word match only."""
    return " ".join(w for w in re.split(r"\s+", text or "") if w.lower().strip(".,:;()") not in _STOP_WORDS)


def _listing_name(skill: Skill) -> str:
    """The name the model call sees: the Arabic name beside it, so an Arabic request matches."""
    return f"{skill.name} ({skill.name_ar})" if skill.name_ar else skill.name


def _parse(answer: str, count: int) -> int | None:
    """The number answered (0 = none), or ``None`` when the answer is not one of them."""
    text = answer.strip().lower()
    if text.startswith("none"):
        return 0
    match = _NUMBER.search(text)
    if match is None:
        return None
    value = int(match.group(1))
    return value if 0 <= value <= count else None
