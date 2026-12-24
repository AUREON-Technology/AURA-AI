"""Evidence assessment: does this question need external research before it is answered?

Until now AURA searched the web only when the message *looked* like a web request (a keyword list,
``domain/web_intent.py``). A question with no such word -- "who is the CEO of Twitter", "did Al Ahly
win" -- reached the model alone, which answered from memory: stale, or invented. Nothing in the
turn asked whether the answer could be trusted. A model's own tool calls execute nothing (ADR-006),
so the model cannot notice mid-answer that it should look something up. The decision has to be made
*before* the answer, and this module is where.

One assessment per turn, three separate questions (the model answers them as booleans; the decision
is then computed here, in code, so a confident-sounding model cannot talk its way out of research):

* **freshness** -- could the answer have changed since a model's training data was collected?
* **evidence_sufficient** -- does the evidence actually in front of the turn support a reliable answer?
  The model's own recollection is *not* evidence.
* **conversation_sufficient** -- is everything needed already in the conversation, its summary and
  anchors, memory, or retrieved documents (a price quoted an hour ago that the question only asks
  to compute with)?

``needs_research = not conversation_sufficient and (freshness or not evidence_sufficient
or kind == "verification")``. Two deterministic overrides sit on top: with no evidence at all a
fresh fact cannot be "sufficient", and conversation evidence older than the configured idle time is
not trusted for a fresh fact.

Everything that can be decided without a model is: strong keyword requests skip the call (the
answer is already "search"), chit-chat/arithmetic/translation skip it, and a failed, slow or
malformed assessment falls back to the behaviour before this module existed.

The search query the model proposes is *data from a model that has read private memory and
untrusted documents*, and it leaves the building. :func:`safe_query` therefore keeps only words the
person said or words that appear nowhere in that context, so a poisoned document cannot ask for a
secret to be searched.

Stdlib and ``domain`` only (ADR-001); the router and prompts arrive as arguments.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from ..domain.llm import CompletionRequest, SamplingParams
from ..domain.messages import Conversation, Message
from ..domain.output_schema import parse_structured
from ..domain.text import fold_arabic
from ..observability.logging import get_logger

__all__ = [
    "EVIDENCE_KINDS",
    "EVIDENCE_REQUEST_SCHEMA",
    "EVIDENCE_SCHEMA",
    "EvidenceAssessor",
    "EvidenceDecision",
    "EvidenceInput",
    "derive_decision",
    "has_freshness_cue",
    "is_small_talk",
    "looks_self_contained",
    "results_support_query",
    "safe_query",
]

logger = get_logger("planning.evidence")

EVIDENCE_KINDS = ("freshness", "insufficient_evidence", "verification", "none")

#: The answer's shape, in the JSON-Schema subset ``domain/output_schema.py`` checks (the repository's
#: structured-output convention, ADR-029). Passed to a provider as a JSON-mode hint when one exists.
EVIDENCE_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "properties": {
        "freshness": {"type": "boolean", "description": "the answer may have changed since training"},
        "evidence_sufficient": {"type": "boolean", "description": "the evidence below supports an answer"},
        "conversation_sufficient": {"type": "boolean", "description": "all that is needed is already present"},
        "public": {"type": "boolean", "description": "the answer is a public, world fact, not the person's own data"},
        "kind": {"type": "string", "enum": list(EVIDENCE_KINDS)},
        "reason": {"type": "string", "description": "one short sentence"},
        "query": {"type": "string", "description": "what to search for, or empty"},
    },
    "required": ["freshness", "evidence_sufficient", "conversation_sufficient", "kind", "reason"],
}

#: The same shape as it is *asked for*: every property required and no other allowed, because a strict
#: structured-output API refuses any looser schema. With ``public`` and ``query`` optional the live
#: provider answered assessments with a 400, and no question was judged to need research (2026-12-24).
#: The answer is still checked against :data:`EVIDENCE_SCHEMA`, so a model that omits one is accepted.
EVIDENCE_REQUEST_SCHEMA: Mapping[str, Any] = {
    **EVIDENCE_SCHEMA,
    "required": list(EVIDENCE_SCHEMA["properties"]),
    "additionalProperties": False,
}

_MAX_QUERY_CHARS = 200
_MAX_REASON_CHARS = 200


# --------------------------------------------------------------------------------------
# The decision
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EvidenceDecision:
    """What the assessment concluded, and where the conclusion came from.

    ``source``: ``model`` (the structured assessment), ``keyword`` (a strong web request; no model
    call), ``skipped`` (no call was made: ``detail`` says why) or ``fallback`` (the call failed:
    ``detail`` is ``timeout`` / ``invalid`` / ``error``). A ``skipped`` or ``fallback`` decision
    never asks for research by itself -- the turn then behaves as it did before assessments.
    """

    needs_research: bool
    kind: str = "none"
    reason: str = ""
    query: str = ""
    freshness: bool | None = None
    evidence_sufficient: bool | None = None
    conversation_sufficient: bool | None = None
    #: The answer concerns public facts, not the person's own records, documents or accounts. Only a
    #: public question may be sent to the web (the query leaves the building), and only a public
    #: question may be handed to research after a tool came back empty. ``True`` when the model said
    #: nothing; a model that says ``false`` keeps a private question off the web.
    public_answerable: bool = True
    source: str = "skipped"
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "needs_research": self.needs_research, "kind": self.kind, "reason": self.reason,
            "source": self.source, "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class EvidenceInput:
    """The evidence the assessor reads: bounded, text only, never tool arguments or secrets."""

    recent: tuple[tuple[str, str], ...] = ()
    summary: str = ""
    memories: tuple[str, ...] = ()
    retrieval: tuple[str, ...] = ()
    #: Seconds since the session was last active; ``None`` when unknown or a new session.
    idle_s: float | None = None

    def has_any(self) -> bool:
        return bool(self.recent or self.summary.strip() or self.memories or self.retrieval)

    def user_text(self) -> str:
        return " ".join(text for role, text in self.recent if role == "user")

    def context_text(self) -> str:
        """Everything that is not the person's own words: where private or hostile text lives."""
        assistant = " ".join(text for role, text in self.recent if role != "user")
        return " ".join((self.summary, assistant, *self.memories, *self.retrieval))

    def render(self) -> str:
        parts: list[str] = []
        if self.recent:
            parts.append("Conversation (oldest first):\n" + "\n".join(
                f"- {role}: {_clip(text, 260)}" for role, text in self.recent[-4:]
            ))
        if self.summary.strip():
            parts.append("Earlier in the conversation (summary and verbatim anchors):\n"
                         + _clip(self.summary, 700))
        if self.memories:
            parts.append("Memory:\n" + "\n".join(f"- {_clip(m, 160)}" for m in self.memories[:3]))
        if self.retrieval:
            parts.append("Retrieved documents:\n" + "\n".join(f"- {_clip(r, 200)}" for r in self.retrieval[:3]))
        if not parts:
            return "(no earlier conversation, memory or retrieved documents)"
        return "\n\n".join(parts)


def _clip(text: str, limit: int) -> str:
    flat = " ".join((text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def derive_decision(
    raw: Mapping[str, Any],
    *,
    message: str,
    evidence: EvidenceInput,
    stale_after_s: float,
    tainted: bool = False,
) -> EvidenceDecision:
    """The decision computed from the model's three booleans. Pure; the only place the rule lives."""
    fresh = bool(raw.get("freshness"))
    sufficient = bool(raw.get("evidence_sufficient"))
    in_conversation = bool(raw.get("conversation_sufficient"))
    kind_said = str(raw.get("kind") or "none")
    detail = ""

    # A model's recollection is not evidence. With nothing in front of the turn, a fact that can
    # change is neither supported nor already in the conversation, whatever the model believes.
    if fresh and not evidence.has_any():
        sufficient = in_conversation = False
        detail = "no_evidence"
    # Old conversation is not evidence for a fresh fact: a figure quoted before a long idle gap.
    if fresh and in_conversation and evidence.idle_s is not None and evidence.idle_s > stale_after_s:
        in_conversation = False
        detail = "conversation_stale"

    public = raw.get("public", True) is not False
    needs = (
        public and (not in_conversation) and (fresh or not sufficient or kind_said == "verification")
    )
    if not public:
        detail = detail or "private"
    if not needs:
        kind = "none"
    elif fresh:
        kind = "freshness"
    elif not sufficient:
        kind = "insufficient_evidence"
    else:
        kind = "verification"
    query = safe_query(
        str(raw.get("query") or ""), message=message,
        user_text=evidence.user_text(), context_text=evidence.context_text(), tainted=tainted,
    ) if needs else ""
    return EvidenceDecision(
        needs_research=needs, kind=kind, reason=_clip(str(raw.get("reason") or ""), _MAX_REASON_CHARS),
        query=query, freshness=fresh, evidence_sufficient=sufficient,
        conversation_sufficient=in_conversation, public_answerable=public, source="model", detail=detail,
    )


# --------------------------------------------------------------------------------------
# The query leaves the building
# --------------------------------------------------------------------------------------

_WORD = re.compile(r"[\w][\w.\-']*", re.UNICODE)
_URL_OR_EMAIL = re.compile(r"https?://\S+|www\.\S+|\S+@\S+\.\S+", re.IGNORECASE)


def _words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(fold_arabic(text or ""))}


def safe_query(
    proposed: str, *, message: str, user_text: str = "", context_text: str = "", tainted: bool = False,
) -> str:
    """A search query for ``proposed`` that cannot carry private or planted text out.

    A word survives when the person said it (in this message or the ones shown) or when it appears
    nowhere in the memory, documents, summary and replies the assessor read -- so "spot", "official"
    or a product's English name can be added, but a word that came *only* from private memory or an
    untrusted document is dropped. Links and e-mail addresses go unless the person typed them. A
    tainted turn, an empty proposal or a query left with fewer than two words falls back to the
    message itself.
    """
    base = _clip(_URL_OR_EMAIL.sub(" ", message or ""), _MAX_QUERY_CHARS)
    if tainted or not proposed.strip():
        return base
    said = _words(f"{message} {user_text}")
    context_only = _words(context_text) - said
    typed_links = set(_URL_OR_EMAIL.findall(f"{message} {user_text}"))
    cleaned = proposed
    for link in _URL_OR_EMAIL.findall(proposed):
        if link not in typed_links:
            cleaned = cleaned.replace(link, " ")
    kept = [w for w in cleaned.split() if (w_ := _words(w)) and not (w_ & context_only)]
    query = _clip(" ".join(kept), _MAX_QUERY_CHARS)
    return query if len(query.split()) >= 2 else base


# --------------------------------------------------------------------------------------
# What needs no model at all
# --------------------------------------------------------------------------------------

_GREETING = re.compile(
    r"^(?:hi|hello|hey|thanks?|thank you|ok(?:ay)?|yes|no|sure|bye|good (?:morning|evening|night)|"
    r"مرحبا|اهلا|أهلا|هلا|شكرا|شكراً|تمام|اوكي|حاضر|نعم|لا|ايوه|السلام عليكم|صباح الخير|مساء الخير)\W*$",
    re.IGNORECASE,
)
_ARITHMETIC = re.compile(r"^[\d\s+\-*/().,%^=x×÷]+$|^(?:what is|what's|calculate|احسب|كم يساوي)\s+[\d\s+\-*/().,%^x×÷]+\??$",
                         re.IGNORECASE)
_TRANSFORM = re.compile(
    r"^(?:translate|translation|rewrite|rephrase|paraphrase|summari[sz]e|proofread|fix (?:this|the) (?:code|bug)|"
    r"write (?:me )?(?:a|an|some)\b|compose|draft (?:a|an)\b|"
    r"ترجم|اعد صياغة|أعد صياغة|لخص|لخّص|اكتب|اكتبلي|صحح)\b",
    re.IGNORECASE,
)


#: One courtesy phrase, in the folded form :func:`fold_arabic` gives. English, MSA and Egyptian.
_COURTESY = (
    r"(?:hi|hello|hey(?: there)?|thanks?(?: a lot| so much)?|thank you(?: (?:so|very) much)?|"
    r"ok(?:ay)?|sure|great|perfect|cool|nice|bye|good ?bye|see you(?: (?:later|soon|tomorrow))?|"
    r"good (?:morning|afternoon|evening|night)|how are you(?: doing)?(?: today)?|you too|welcome|"
    r"مرحبا|اهلا(?: وسهلا| بيك)?|هلا|هاي|سلام|السلام عليكم(?: ورحمه الله(?: وبركاته)?)?|وعليكم السلام|"
    r"صباح (?:الخير|النور|الفل)|مساء (?:الخير|النور|الفل)|تصبح علي خير|مع السلامه|"
    r"شكرا(?: (?:جزيلا|جدا|ليك|لك|اوي|قوي))?|متشكر(?:ه)?(?: (?:جدا|اوي|قوي))?|تسلم(?: ايدك)?|"
    r"تمام(?: كده)?|اوكي|حاضر|ماشي|طيب|عفوا|العفو|حلو|جميل|ممتاز|"
    r"عامل(?:ه)? ايه|ازيك|اخبارك(?: ايه)?|كيف حالك|كيفك|الحمد لله|"
    r"aura|اورا|يا باشا|يا صديقي)"
)
_SMALL_TALK = re.compile(rf"^\W*{_COURTESY}(?:[\W_]+(?:و)?{_COURTESY})*\W*$", re.IGNORECASE)


def is_small_talk(message: str) -> bool:
    """Whether ``message`` is nothing but greetings, thanks and the like, so nothing in a library
    could help answer it. Every word has to belong to such a phrase: "thanks, what is a nonce?" and
    "تمام، اشرح لي الدرس" are not small talk. ``False`` only means "search as usual"."""
    text = (message or "").strip()
    return len(text) <= 120 and bool(_SMALL_TALK.match(fold_arabic(text)))


def looks_self_contained(message: str) -> bool:
    """Whether ``message`` plainly needs nothing external: a greeting, a bare sum, or a request to
    transform or write text. Deterministic and conservative -- ``False`` only means "ask"."""
    text = (message or "").strip()
    if not text:
        return True
    folded = fold_arabic(text)
    if _GREETING.match(text) or _GREETING.match(folded):
        return True
    if _ARITHMETIC.match(text):
        return True
    if "?" not in text and "؟" not in text and len(text.split()) <= 2:
        return True
    return bool(_TRANSFORM.match(text) or _TRANSFORM.match(folded))


_FRESHNESS_CUE = re.compile(
    r"\b(?:current(?:ly)?|now|latest|newest|recent(?:ly)?|today|tonight|tomorrow|yesterday|"
    r"this\s+(?:week|month|year|season)|as\s+of|at\s+the\s+moment|right\s+now|up[- ]to[- ]date|"
    r"who\s+is\s+the|who's\s+the|who\s+won|did\s+\w+(?:\s+\w+){0,3}\s+(?:win|lose|release|launch)|"
    r"20(?:2[4-9]|3\d))\b",
    re.IGNORECASE,
)
_FRESHNESS_CUE_AR = re.compile(
    r"(?:^|(?<=[^\w]))(?:و|ف|ب|ل|ك)?(?:ال)?(?:"
    r"حالي|حاليا|الان|دلوقتي|دلوقت|اخر|احدث|اجدد|جديد|اليوم|الليله|بكره|امس|"
    r"هذا\s+الاسبوع|هذا\s+الشهر|هذه\s+السنه|هل\s+فاز|من\s+فاز|مين\s+فاز|من\s+هو|مين\s+هو|رئيس|وزير|مدير"
    r")(?=$|[^\w])"
)


def has_freshness_cue(message: str) -> bool:
    """A wide, deterministic hint that the answer may depend on *when* it is asked.

    Not a decision: it only decides whether a ``plan_mode=fast`` turn is worth one assessment. A
    miss costs a fast turn its check; a false hit costs one small model call.
    """
    text = message or ""
    return bool(_FRESHNESS_CUE.search(text) or _FRESHNESS_CUE_AR.search(fold_arabic(text)))


# --------------------------------------------------------------------------------------
# Did the results say anything about the question?
# --------------------------------------------------------------------------------------

_STOP = frozenset(
    "the a an of in on at to for and or is are was were be been what whats which who whom how many much "
    "does do did it its this that these those with from by about as can could would should will "
    "من في على الى إلى عن ما ماذا هل كم هو هي هذا هذه ذلك التي الذي و أو او ثم مع بين لي لك له "
    "ابحث بحث دور اعطني قولي وضح اشرح".split()
)
_NUMBER_ASKED = re.compile(
    r"\b(?:price|rate|cost|how\s+(?:much|many)|number|score|population|age|temperature|percent)\b|"
    r"سعر|اسعار|صرف|كم|عدد|نسبه|درجه|نتيجه",
    re.IGNORECASE,
)


def results_support_query(query: str, snippets: Sequence[str]) -> bool | None:
    """Whether any result text plausibly says something about ``query``; ``None`` if it cannot tell.

    Deterministic and lexical, and deliberately lenient: it exists to catch results that are *about
    something else* (a search for a gold price that returned a recipe), not to fact-check. A result
    supports the query when it contains at least half of the query's content words, and -- when the
    question asks for a quantity -- a number. With no results, or a query with no content words,
    there is nothing to judge.
    """
    wanted = {w for w in _words(query) if len(w) >= 3 and w not in _STOP}
    texts = [t for t in snippets if t and t.strip()]
    if not wanted or not texts:
        return None
    needs_number = bool(_NUMBER_ASKED.search(fold_arabic(query)))
    for text in texts:
        have = _words(text)
        # A word matches itself or a form that contains it ("goldman" is not "gold"; "الذهب" is "ذهب").
        hits = sum(1 for w in wanted if w in have or any(h.endswith(w) or w.endswith(h) for h in have if len(h) >= 3))
        if hits / len(wanted) >= 0.5 and (not needs_number or re.search(r"\d", text)):
            return True
    return False


# --------------------------------------------------------------------------------------
# The assessor
# --------------------------------------------------------------------------------------


class EvidenceAssessor:
    """One structured model call that answers the three questions, bounded and never raising."""

    def __init__(
        self,
        *,
        router: Any,
        prompts: Any,
        timeout_s: float = 8.0,
        stale_after_s: float = 7200.0,
        schema_hint: Callable[[Mapping[str, Any]], Mapping[str, Any] | None] | None = None,
        metrics: Any = None,
        policy: Any = None,
    ) -> None:
        self._router = router
        self._prompts = prompts
        self._timeout_s = float(timeout_s)
        self._stale_after_s = float(stale_after_s)
        self._schema_hint = schema_hint
        self._metrics = metrics
        self._policy = policy

    @property
    def timeout_s(self) -> float:
        return self._timeout_s

    async def assess(
        self, message: str, evidence: EvidenceInput, *, today: str, tainted: bool = False,
    ) -> EvidenceDecision:
        """The decision for ``message``. A cancelled caller is cancelled; every other failure falls
        back to "no research requested" with the reason in ``detail``."""
        started = time.perf_counter()
        try:
            rendered = self._prompts.render("task.evidence_assessment", {
                "message": _clip(message, 600), "evidence": evidence.render(), "today": today,
            })
            hint = self._schema_hint(EVIDENCE_REQUEST_SCHEMA) if self._schema_hint else None
            request = CompletionRequest(
                conversation=Conversation.of([Message.user(rendered.text)]),
                sampling=SamplingParams(temperature=0.0, max_output_tokens=160),
                response_schema=hint,
                policy=self._policy,
                timeout_s=self._timeout_s,
            )
            response = await asyncio.wait_for(self._router.complete(request), timeout=self._timeout_s + 1.0)
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            return self._fallback("timeout", started)
        except Exception:  # noqa: BLE001 - an assessment that cannot be made is not a failed turn
            logger.info("evidence assessment failed; answering as before", exc_info=True)
            return self._fallback("error", started)
        value, errors = parse_structured(getattr(response, "text", "") or "", EVIDENCE_SCHEMA)
        if errors or not isinstance(value, dict):
            logger.info("evidence assessment was not valid structured output",
                        extra={"errors": errors[:3]})
            return self._fallback("invalid", started)
        decision = derive_decision(
            value, message=message, evidence=evidence, stale_after_s=self._stale_after_s, tainted=tainted,
        )
        self._observe(started)
        return decision

    def _fallback(self, detail: str, started: float) -> EvidenceDecision:
        self._observe(started)
        return EvidenceDecision(needs_research=False, source="fallback", detail=detail)

    def _observe(self, started: float) -> None:
        metrics = self._metrics
        if metrics is None:
            return
        try:
            metrics.evidence_assessment_ms.observe((time.perf_counter() - started) * 1000.0)
        except Exception:  # noqa: BLE001 - a metric never fails a turn
            logger.debug("evidence metric failed", exc_info=True)


def render_for_log(decision: EvidenceDecision) -> str:
    """One line for a log: the verdict and its source, never the message or the query."""
    return json.dumps(decision.as_dict(), ensure_ascii=False, sort_keys=True)
