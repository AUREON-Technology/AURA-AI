"""What a turn says about the web pages it found and opened (docs/plans/web-answer-evidence_plan.md).

The record itself is :class:`~aura_core.domain.web_reads.WebReads`, filled by ``web_search`` and
``fetch_url``. Here the kernel reads it back, the same way for a live answer and a complete one: what the
model is told, the line an answer starts with when no page opened, the source cards, the addresses in the
text, and what the apps are sent about it.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..domain.answer_sources import WebSource
from ..domain.planning import StepKind, StepStatus
from ..domain.web_links import PageNames
from ..domain.web_reads import WebReads, link_target, results_for_prompt
from ..prompts.language import reply_language
from ..text.support import supports
from .turn_scope import current_turn_lookups

__all__ = ["WEB_TOOLS", "WebTurnsMixin"]

WEB_TOOLS = frozenset({"web_search", "fetch_url", "research_topic"})
#: Pages shown as sources that were only seen in the search results.
_SEEN_SHOWN = 5


def _reads() -> WebReads:
    lookups = current_turn_lookups()
    return lookups.web_reads if lookups is not None else WebReads()


class WebTurnsMixin:
    """The kernel's web half. Everything here is a no-op for a turn that never looked at the web."""

    def _web_note(self, request: Any) -> list[str]:
        """For the model, on the SYSTEM channel: which pages it has read and which it has not."""
        prose = request.response_schema is None and not self._codes(request)  # type: ignore[attr-defined]
        note = _reads().note(cite=prose)
        return [note] if note else []

    @staticmethod
    def _shown_tool_results(tool_results: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
        reads = _reads()
        return [(label, results_for_prompt(label, text, reads)) for label, text in tool_results]

    @staticmethod
    def _told_by_web_note(plan: Any) -> set[str]:
        """The steps whose missing output :meth:`_web_note` already accounts for: a page read that failed,
        and the answer waiting for it."""
        if not _reads().tried:
            return set()
        steps = list(getattr(plan, "steps", ()))
        pages = {s.id.value for s in steps if s.tool == "fetch_url" and s.status is StepStatus.FAILED}
        return pages | WebTurnsMixin._answers_held_up_by_web(steps)

    @staticmethod
    def _answers_held_up_by_web(steps: Sequence[Any]) -> set[str]:
        """Closing steps that did not run only because web steps failed. The answer was still written."""
        stuck = [s for s in steps if s.kind is StepKind.TOOL
                 and s.status in (StepStatus.FAILED, StepStatus.BLOCKED)]
        if not stuck or any(s.tool not in WEB_TOOLS for s in stuck):
            return set()
        return {s.id.value for s in steps if s.kind is StepKind.RESPOND and s.status is StepStatus.BLOCKED}

    def _live_step_notes(self, outcome: Any) -> list[str]:
        """The step notes of a live answer: only when a tool step failed or never ran, so that the model is
        not left to guess what is missing from its context."""
        steps = getattr(getattr(outcome, "plan", None), "steps", ())
        if any(s.kind is StepKind.TOOL and s.status in (StepStatus.FAILED, StepStatus.BLOCKED) for s in steps):
            return self._step_notes(outcome)  # type: ignore[attr-defined]
        return []

    def _words_for_people(self, request: Any) -> bool:
        """Whether this answer is prose a person reads: not code, not structured output, not a helper's
        report to another agent."""
        return (request.response_schema is None and request.delegation_depth == 0
                and not self._codes(request))  # type: ignore[attr-defined]

    def _web_notice(self, request: Any) -> str | None:
        """The line the answer starts with when no page opened. The server writes it, so it is there
        whatever the model says next."""
        if not self._words_for_people(request):
            return None
        return _reads().notice(reply_language(request.message, request.preferred_language) or "en")

    def _page_names(self, request: Any) -> PageNames | None:
        reads = _reads()
        return PageNames(reads) if reads.pages and self._words_for_people(request) else None

    @staticmethod
    def _web_sources(request: Any, answer: str) -> tuple[WebSource, ...]:
        """The pages behind an answer: those opened, and those only seen in the search results that the
        answer points at or repeats."""
        reads = _reads()
        arabic = (reply_language(request.message, request.preferred_language) or "en") == "ar"
        sources: list[WebSource] = []
        seen = 0
        for page in reads.pages.values():
            if not page.opened and not page.searched:
                continue
            supported = supports(answer, page.text if page.opened else f"{page.title}\n{page.snippet}")
            named = link_target(page.url) in answer or f"{page.ref}]" in answer or f"{page.ref}】" in answer
            if not page.opened:
                if not (named or supported or (supported is None and not reads.opened)):
                    continue
                seen += 1
                if seen > _SEEN_SHOWN and not named:
                    continue
            detail = page.site
            if not page.opened:
                detail += " · ظهرت في البحث بس" if arabic else " · seen in search only"
            sources.append(WebSource(ref=page.ref, title=page.name, url=page.url, site=page.site,
                                     opened=page.opened, detail=detail, supported=supported))
        return tuple(sources)

    def _web_summary(self, request: Any) -> Mapping[str, Any] | None:
        return _reads().as_dict(self._web_notice(request))
