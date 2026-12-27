"""What may not appear in AURA's public library: adult content (owner decision, 2026-12-24).

The library every person reads from is filled by a nightly refresh, and until now nothing looked at
what an article was *about*: Wikipedia's most-read pages brought in an article on pornography, and a
chat about finished exams listed it as a source.

Two places ask :func:`is_adult_content`: the refresh, before it stores an article of a global source
(``learning/knowledge_refresh.py``), and :class:`LibraryPolicy` at search time, so articles stored
before the filter existed are hidden from every search without deleting anything. A person's own
documents are never judged.

It is a word list on the title and the opening, on purpose: it is deterministic, costs nothing, and
an operator can see why a title was held. Health, medicine, law and education about these subjects
stay (:data:`_CARE`): "Treatment of pornography addiction" is not adult content. What it gets
wrong a Super Admin corrects in the console, by allowing the article. Stdlib only.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from typing import Any, Awaitable, Callable, Iterable

from ..domain.identifiers import DocumentId
from ..domain.knowledge import RetrievedChunk
from ..observability.logging import get_logger
from ..text import fold

__all__ = ["ALLOWED_KEY", "HELD_KEY", "LibraryPolicy", "is_adult_content"]

logger = get_logger("aura.knowledge.content_policy")

#: ``KnowledgeSource.metadata`` keys: the document ids a Super Admin allowed, and the articles the
#: last refresh held back (``[{"id", "title", "uri"}]``).
ALLOWED_KEY = "allowed_documents"
HELD_KEY = "held_back"

#: How much of an article's start is read. An encyclopedia says what its subject is in the first
#: sentences, and a passing mention further down is not what an article is about.
_OPENING_CHARS = 400

_AR_START = r"(?<![\u0621-\u064A])(?:و|ف|ب|ل|ك)?(?:ال)?"
_AR_END = r"(?![\u0621-\u064A])"

#: Subjects that are adult content as a title. Arabic is matched folded (ة -> ه, إ -> ا), with its
#: attached article and prepositions; "اباحه" (permission, a term of Islamic law) is another word.
_TITLE = re.compile(
    r"\bporn\w*|\bhentai\b|\bsex tapes?\b|\berotic (?:film|video|massage|literature)s?\b|"
    r"\b(?:adult|sex) (?:film|video|movie|entertainment|website)s?\b|\b(?:oral|anal|group) sex\b|"
    r"\bsex positions?\b|\bkama ?sutra\b|\bstriptease\b|\bstrip clubs?\b|\bcamgirls?\b|\bonlyfans\b|"
    r"\bx(?:videos|nxx|hamster)\b|\bbrazzers\b|\bplayboy\b|"
    + _AR_START + r"(?:اباحي(?:ه|ات|ين|ون)?|بورنو(?:غرافيا|جرافيا)?|بورن هاب|سكس|هنتاي|كاماسوترا|كاما سوترا)" + _AR_END
    + r"|" + _AR_START + r"جنس (?:فموي|شرجي|جماعي)" + _AR_END
    + r"|" + _AR_START + r"(?:وضعيات|اوضاع) (?:ال)?جنسيه" + _AR_END,
    re.IGNORECASE,
)

#: What an opening says when its subject is one: a performer, a studio, a site or a film. Narrower
#: than the title list, because an opening mentions more than it is about.
_OPENING = re.compile(
    r"\b(?:porn(?:ographic)?|adult[- ]film|adult[- ]video|adult entertainment) "
    r"(?:actor|actress|star|performer|model|director|producer|studio|company|website|site|film|magazine)s?\b|"
    + _AR_START + r"(?:ممثل(?:ه|ات|ين)?|نجم(?:ه|ات)?|عارضه|مخرج|منتج|شركه|موقع|مواقع|افلام|فيلم|مجله)"
    r"(?: [\u0621-\u064A]+)? (?:ال)?اباحي(?:ه|ات|ين|ون)?" + _AR_END,
    re.IGNORECASE,
)

#: Health, medicine, law, protection and study: with one of these in the title, the article is
#: about the subject's harm, treatment or rules, not an instance of it.
_CARE = re.compile(
    r"\b(?:addict\w*|treat\w*|therap\w*|disorder\w*|health\w*|disease\w*|infection\w*|infected|prevent\w*|"
    r"cancer\w*|hiv|aids|sti|std|risks?|laws?|legal\w*|legislation|regulat\w*|crimes?|criminal\w*|abuse\w*|"
    r"exploit\w*|traffick\w*|protect\w*|education\w*|effects?|impact\w*|stud(?:y|ies)|research|survey\w*|"
    r"adolescen\w*|psycholog\w*|detect\w*|filter\w*|classif\w*)\b|"
    + _AR_START + r"(?:ادمان|علاج|صحه|صحي|مرض|امراض|وقايه|سرطان|قانون|قوانين|تشريع|جريمه|جرائم|مكافحه|"
    r"حمايه|استغلال|اتجار|توعيه|تعليم|تربيه|اثر|اثار|تاثير|اضرار|دراسه|بحث|حكم|تحريم)" + _AR_END,
    re.IGNORECASE,
)


def is_adult_content(title: str, opening: str = "") -> bool:
    """Whether an article is adult content, by its title and its first sentences."""
    folded = fold(title or "")
    if _CARE.search(folded):
        return False
    if _TITLE.search(folded):
        return True
    return bool(_OPENING.search(fold((opening or "")[:_OPENING_CHARS])))


class LibraryPolicy:
    """Hides adult articles of the public library from search, whenever they were stored.

    ``documents`` is the document store; ``allowed`` returns the document ids a Super Admin has
    allowed. Both answers are kept in this process: a verdict per document version (it cannot
    change), the allowed ids for ``allowed_ttl_s``, so an Allow reaches every worker within that
    time without a read per search.
    """

    def __init__(
        self,
        *,
        documents: Any,
        allowed: Callable[[], Awaitable[Iterable[str]]] | None = None,
        allowed_ttl_s: float = 60.0,
        max_cached: int = 4096,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._documents = documents
        self._allowed = allowed
        self._ttl = allowed_ttl_s
        self._max = max_cached
        self._monotonic = monotonic
        self._verdicts: OrderedDict[tuple[str, int], bool] = OrderedDict()
        self._allowed_ids: frozenset[str] = frozenset()
        self._allowed_until = float("-inf")

    async def visible(self, chunks: Iterable[RetrievedChunk]) -> list[RetrievedChunk]:
        """``chunks`` without passages of the public library's adult articles."""
        kept: list[RetrievedChunk] = []
        for item in chunks:
            if item.chunk.owner_id is None and await self._hidden(item):
                continue
            kept.append(item)
        return kept

    async def _hidden(self, item: RetrievedChunk) -> bool:
        chunk = item.chunk
        key = (chunk.document_id.value, chunk.document_version)
        verdict = self._verdicts.get(key)
        if verdict is None:
            title = str((chunk.metadata or {}).get("title") or "")
            opening = chunk.content if chunk.index == 0 else await self._opening(chunk.document_id, key[1])
            verdict = is_adult_content(title, opening if opening is not None else chunk.content)
            if opening is not None:
                self._verdicts[key] = verdict
                while len(self._verdicts) > self._max:
                    self._verdicts.popitem(last=False)
        else:
            self._verdicts.move_to_end(key)
        return verdict and key[0] not in await self._allowed_now()

    async def _opening(self, document_id: DocumentId, version: int) -> str | None:
        try:
            for chunk in await self._documents.chunks_for(document_id, version):
                if chunk.index == 0:
                    return str(chunk.content)
        except Exception as exc:  # noqa: BLE001 -- judged on the passage itself instead, and not remembered
            logger.warning("could not read an article's opening", extra={"error": type(exc).__name__})
            return None
        return ""

    async def _allowed_now(self) -> frozenset[str]:
        if self._allowed is None:
            return frozenset()
        now = self._monotonic()
        if now >= self._allowed_until:
            try:
                self._allowed_ids = frozenset(await self._allowed())
            except Exception as exc:  # noqa: BLE001 -- keep the last known list; a hidden article stays hidden
                logger.warning("could not read the allowed articles", extra={"error": type(exc).__name__})
            self._allowed_until = now + self._ttl
        return self._allowed_ids
