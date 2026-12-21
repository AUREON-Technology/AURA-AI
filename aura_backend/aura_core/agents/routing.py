"""Which agent answers a prompt, and which others help (ADR-079).

A turn that asks for ``agent="auto"`` is routed here before anything else reads it:

1. **Sticky follow-up.** A short message after an answer from a known agent ("and next week?",
   "make it shorter") stays with that agent, unless its words clearly belong to another one.
2. **One short model call.** The guarded message and each candidate's name and one-line hint; the
   model answers a lead and, only when the request has separate parts, up to two helpers with a
   one-line sub-task each, as JSON. A few dozen output tokens and a hard timeout.
3. **Words.** On a timeout, a failure or an answer that is not valid, a keyword score decides the
   lead (no helpers), and the decision says so. With nothing scoring, the orchestrator answers.

The call is made inside the turn's data scope (ADR-030), so it reaches only providers the turn
itself may use. Its prompt holds the person's own message and the candidates' names and hints --
a custom agent's are the person's own words -- and nothing else: no history, no retrieved content.

Candidates are the personas with a ``routing_hint`` and the caller's own custom agents built on
one of them. ``analyst`` and ``engineer`` have none, so the router never picks them: they need the
person's consent and are reached only by name.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from ..domain.custom_agents import CustomAgent, custom_spec_id
from ..domain.llm import CompletionRequest, SamplingParams
from ..domain.messages import Conversation, Message
from ..llm.router import generation_purpose
from ..domain.web_intent import has_strong_web_intent, with_earlier_question
from .registry import AgentRegistry

__all__ = [
    "AUTO_AGENT",
    "AgentRouter",
    "DEFAULT_AGENT",
    "ROUTE_MODES",
    "RouteCandidate",
    "RouteDecision",
    "RouteHelper",
    "route_candidates",
]

logger = logging.getLogger(__name__)

#: The ``agent`` value that asks the kernel to choose.
AUTO_AGENT = "auto"
ROUTE_MODES = ("model", "words", "off")
DEFAULT_AGENT = "orchestrator"

_WEB_TOOLS = frozenset({"web_search", "fetch_url"})
#: The persona that holds the web tools, and how long its helper turn may run. Shorter than the
#: router's general helper deadline: a search and one generation, and the lead is waiting.
WEB_HELPER_AGENT = "research_agent"
WEB_HELPER_DEADLINE_S = 60.0
_MAX_PROMPT_CHARS = 2000
_MAX_SUBTASK_CHARS = 300
_MAX_DESCRIPTION_CHARS = 200
#: A follow-up this short keeps the previous agent without a model call.
_STICKY_MAX_WORDS = 6

#: Words that point at a built-in persona, for the word fallback and the sticky check. English and
#: Arabic, lower case; a phrase matches as a substring, a single word as a whole word.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "task_planner": (
        "task", "tasks", "todo", "to-do", "remind", "reminder", "reminders", "schedule", "calendar",
        "meeting", "appointment", "agenda", "deadline", "plan my", "organize", "organise", "routine",
        "مهمة", "مهام", "مهامي", "تذكير", "ذكرني", "جدول", "موعد", "اجتماع", "تقويم", "نظم", "تنظيم", "خطة",
    ),
    "finance_advisor": (
        "budget", "money", "expense", "expenses", "spend", "spending", "saving", "savings", "invest",
        "investment", "loan", "debt", "salary", "income", "finance", "financial", "tax", "bank",
        "مال", "فلوس", "ميزانية", "مصروف", "مصاريف", "ادخار", "استثمار", "قرض", "دين", "راتب", "ضريبة",
    ),
    "health_companion": (
        "health", "healthy", "sleep", "diet", "exercise", "workout", "calories", "weight", "symptom",
        "symptoms", "doctor", "medicine", "stress", "meditation", "fitness", "nutrition", "steps",
        "صحة", "نوم", "رياضة", "تمرين", "تمارين", "وزن", "حمية", "رجيم", "طبيب", "دواء", "توتر",
    ),
    "research_agent": (
        "research", "search", "look up", "sources", "latest", "news", "article", "paper", "papers",
        "study", "studies", "summarize", "summarise", "summary", "find out", "web",
        "ابحث", "بحث", "مصادر", "أخبار", "اخبار", "دراسة", "مقال", "لخص", "ملخص",
    ),
    "coding_agent": (
        "code", "coding", "bug", "error", "exception", "function", "python", "javascript",
        "typescript", "dart", "flutter", "sql", "regex", "script", "debug", "compile", "api",
        "stack trace", "refactor",
        "كود", "برمجة", "برنامج", "دالة", "بايثون", "خطأ برمجي",
    ),
    "decision_agent": (
        "decide", "decision", "choose", "should i", "which is better", "pros and cons", "trade-off",
        "tradeoff", "versus", " vs ", "option", "options", "compare",
        "قرار", "أختار", "اختار", "أفضل", "افضل", "قارن", "مقارنة", "إيجابيات", "سلبيات",
    ),
}

_SYSTEM = (
    "You route a user's request to the assistant agents best suited to it. Choose one lead agent, "
    "who answers the user. Add helper agents only when the request clearly has separate parts that "
    "need another agent's specialty; most requests need no helpers. Give each helper one short "
    "sub-task written as an instruction to it. Answer with JSON only, in this form: "
    '{"lead": <number>, "helpers": [{"agent": <number>, "task": "<sub-task>"}]}'
)
_WORD = re.compile(r"[\w'-]+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    """One agent the router may choose: a built-in persona, or the caller's own custom agent."""

    id: str
    name: str
    hint: str
    #: The built-in persona this candidate runs on (its own id for a built-in).
    base_id: str
    custom_agent: CustomAgent | None = None
    #: Whether the persona is *granted* a web tool (``web_search`` / ``fetch_url``, or every tool).
    #: A grant, not availability: whether the deployment registers one is ``web_available``.
    web: bool = False


@dataclass(frozen=True, slots=True)
class RouteHelper:
    agent: RouteCandidate
    subtask: str
    #: How long this helper may run before the lead answers without it; ``None`` is the router's
    #: ``helper_deadline_s``.
    deadline_s: float | None = None


@dataclass(frozen=True, slots=True)
class RouteDecision:
    lead: RouteCandidate
    helpers: tuple[RouteHelper, ...] = ()
    #: ``model`` | ``words`` | ``words_fallback`` | ``sticky`` | ``off`` | ``fallback``
    method: str = "model"
    #: What became of each helper, filled in by the kernel: ``agent id -> done|failed|timeout``.
    outcomes: dict[str, str] = field(default_factory=dict)
    #: A research helper was added because the message needs the web and the lead has no web tool.
    web_assist: bool = False

    @property
    def team(self) -> bool:
        return bool(self.helpers)

    def as_dict(self) -> dict[str, Any]:
        agents: list[dict[str, Any]] = [
            {"id": self.lead.id, "name": self.lead.name, "role": "lead", "status": "done"}
        ]
        for helper in self.helpers:
            agents.append({
                "id": helper.agent.id, "name": helper.agent.name, "role": "helper",
                "status": self.outcomes.get(helper.agent.id, "pending"), "task": helper.subtask,
            })
        route: dict[str, Any] = {"method": self.method, "lead": self.lead.id, "agents": agents}
        if self.web_assist:
            route["web_assist"] = True
        return route


def route_candidates(
    registry: AgentRegistry | None,
    *,
    capabilities: Sequence[str] = (),
    custom_agents: Iterable[CustomAgent] = (),
) -> tuple[RouteCandidate, ...]:
    """The agents a turn may be routed to, built-ins first, in registry order.

    A built-in counts when it has a ``routing_hint`` and resolves to itself for this caller (no
    missing capability). A custom agent counts when its base persona does.
    """
    if registry is None:
        return (RouteCandidate(DEFAULT_AGENT, "Orchestrator", "", DEFAULT_AGENT),)
    built_in: dict[str, RouteCandidate] = {}
    for spec in registry:
        if not spec.routing_hint:
            continue
        if registry.resolve(spec.id, capabilities=capabilities).id != spec.id:
            continue
        built_in[spec.id] = RouteCandidate(
            spec.id, spec.name, spec.routing_hint, spec.id, web=_grants_web(spec),
        )
    if DEFAULT_AGENT not in built_in:
        built_in[DEFAULT_AGENT] = RouteCandidate(
            DEFAULT_AGENT, "Orchestrator", "", DEFAULT_AGENT, web=True,
        )
    customs = [
        RouteCandidate(
            id=custom_spec_id(agent.id),
            name=agent.name,
            hint=(agent.description or f"A version of {built_in[agent.base_agent_id].name}")[
                :_MAX_DESCRIPTION_CHARS
            ],
            base_id=agent.base_agent_id,
            custom_agent=agent,
            web=built_in[agent.base_agent_id].web,
        )
        for agent in custom_agents
        if agent.base_agent_id in built_in
    ]
    return (*built_in.values(), *customs)


def _grants_web(spec: Any) -> bool:
    """Whether a persona's grant names a web tool; ``allowed_tools=None`` grants every tool."""
    allowed = getattr(spec, "allowed_tools", None)
    return allowed is None or bool(set(allowed) & _WEB_TOOLS)


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


#: Arabic attaches the article and some prepositions to the word ("بالميزانية"); a keyword is
#: matched against the word with each of these taken off the front, longest first.
_ARABIC_PREFIXES = ("وبال", "فال", "بال", "كال", "وال", "لل", "ال", "و", "ب", "ف", "ل", "ك")


def _forms(word: str) -> set[str]:
    forms = {word}
    if word and not word.isascii():
        for prefix in _ARABIC_PREFIXES:
            if word.startswith(prefix) and len(word) - len(prefix) >= 2:
                forms.add(word[len(prefix):])
    return forms


def _keyword_hits(text: str, keywords: Iterable[str]) -> int:
    lowered = f" {text.lower()} "
    words: set[str] = set()
    for word in _words(text):
        words |= _forms(word)
    hits = 0
    for keyword in keywords:
        if " " in keyword.strip() or "-" in keyword:
            hits += keyword in lowered
        else:
            hits += keyword.strip() in words
    return hits


def word_scores(message: str, candidates: Sequence[RouteCandidate]) -> list[tuple[RouteCandidate, int]]:
    """Each candidate with its keyword hits, best first (ties keep the given order).

    A built-in scores on its keywords. A custom agent scores on the words of its name and hint
    that the message shares (four letters or more), plus one, so the person's own agent wins a
    tie with the persona it was built on.
    """
    scored: list[tuple[RouteCandidate, int]] = []
    message_words = set(_words(message))
    for candidate in candidates:
        if candidate.custom_agent is None:
            score = _keyword_hits(message, KEYWORDS.get(candidate.id, ()))
        else:
            own = {w for w in _words(f"{candidate.name} {candidate.hint}") if len(w) >= 4}
            shared = len(own & message_words)
            score = shared + 1 if shared else 0
        scored.append((candidate, score))
    return sorted(scored, key=lambda pair: -pair[1])


class AgentRouter:
    def __init__(
        self,
        router: Any,
        *,
        mode: str = "model",
        timeout_s: float = 6.0,
        max_agents: int = 3,
        helper_deadline_s: float = 120.0,
    ) -> None:
        if mode not in ROUTE_MODES:
            raise ValueError(f"agent routing mode must be one of {ROUTE_MODES}")
        if max_agents < 1:
            raise ValueError("max_agents must be at least 1")
        self._router = router
        self.mode = mode
        self._timeout_s = timeout_s
        self.max_agents = max_agents
        #: How long one helper turn may run before the lead answers without it (``kernel/team.py``).
        self.helper_deadline_s = helper_deadline_s

    async def choose(
        self,
        message: str,
        candidates: Sequence[RouteCandidate],
        *,
        previous: str | None = None,
        web_available: bool = False,
        previous_user: str | None = None,
    ) -> RouteDecision:
        """Who leads this turn and who helps, and how that was decided. Never raises.

        ``web_available`` says the deployment registers a web tool. With it, a message that asks
        for something only the web can answer never ends up with a lead that cannot search and no
        helper that can: a research helper is added (:meth:`_with_web_help`).
        ``previous_user`` is the person's question before this message, for a follow-up like "and
        its price in EGP" whose subject lives there.
        """
        decision = await self._choose(message, candidates, previous=previous)
        return self._with_web_help(
            decision, message, candidates, web_available=web_available, previous_user=previous_user,
        )

    def _with_web_help(
        self,
        decision: RouteDecision,
        message: str,
        candidates: Sequence[RouteCandidate],
        *,
        web_available: bool,
        previous_user: str | None,
    ) -> RouteDecision:
        """``decision`` plus a research helper when the lead cannot search and the message needs it.

        Found in a live chat (2026-12-20): "price of a 21-carat gram" stayed with the Finance
        Advisor -- a short follow-up keeps the previous agent without asking the model -- and that
        persona holds no web tool, so it answered "I have no current data". The first message of
        the same chat had been routed with a research helper and was answered from the web. This
        applies that same shape to every turn, instead of leaving it to the routing model, and
        without widening any persona's tool grant.
        """
        if not web_available or decision.method in ("off", "fallback"):
            return decision
        if decision.lead.web or any(h.agent.web for h in decision.helpers):
            return decision
        if not has_strong_web_intent(message):
            return decision
        if len(decision.helpers) >= self.max_agents - 1:
            return decision
        helper_agent = next((c for c in candidates if c.id == WEB_HELPER_AGENT and c.web), None)
        if helper_agent is None:
            return decision
        subtask = with_earlier_question(message.strip()[:_MAX_SUBTASK_CHARS], previous_user)
        helper = RouteHelper(agent=helper_agent, subtask=subtask, deadline_s=WEB_HELPER_DEADLINE_S)
        return RouteDecision(
            lead=decision.lead, helpers=(*decision.helpers, helper), method=decision.method,
            web_assist=True,
        )

    async def _choose(
        self,
        message: str,
        candidates: Sequence[RouteCandidate],
        *,
        previous: str | None = None,
    ) -> RouteDecision:
        default = _find(candidates, DEFAULT_AGENT) or RouteCandidate(
            DEFAULT_AGENT, "Orchestrator", "", DEFAULT_AGENT
        )
        if self.mode == "off" or not candidates:
            return RouteDecision(lead=default, method="off")
        if not message.strip():
            return RouteDecision(lead=default, method="fallback")
        sticky = self._sticky(message, candidates, previous)
        if sticky is not None:
            return RouteDecision(lead=sticky, method="sticky")
        if self.mode == "words" or self._router is None:
            return RouteDecision(lead=self.by_words(message, candidates, default), method="words")
        try:
            answer = await asyncio.wait_for(
                self._ask(message, candidates, previous), timeout=self._timeout_s + 1.0
            )
        except Exception:  # noqa: BLE001 - any failure falls back to the word score, said in the route
            logger.info("agent routing model call failed; using the word score", exc_info=True)
            return RouteDecision(lead=self.by_words(message, candidates, default), method="words_fallback")
        parsed = parse_answer(answer, candidates, max_helpers=self.max_agents - 1)
        if parsed is None:
            return RouteDecision(lead=self.by_words(message, candidates, default), method="words_fallback")
        lead, helpers = parsed
        return RouteDecision(lead=lead, helpers=helpers, method="model")

    def by_words(
        self, message: str, candidates: Sequence[RouteCandidate], default: RouteCandidate
    ) -> RouteCandidate:
        ranked = word_scores(message, candidates)
        if ranked and ranked[0][1] > 0:
            return ranked[0][0]
        return default

    def _sticky(
        self, message: str, candidates: Sequence[RouteCandidate], previous: str | None
    ) -> RouteCandidate | None:
        """The previous agent, for a short follow-up whose words point nowhere else."""
        if not previous or len(_words(message)) > _STICKY_MAX_WORDS:
            return None
        earlier = _find(candidates, previous)
        if earlier is None:
            return None
        ranked = word_scores(message, candidates)
        best, score = ranked[0] if ranked else (earlier, 0)
        if score > 0 and best.id != earlier.id and best.base_id != earlier.base_id:
            return None
        return earlier

    async def _ask(
        self, message: str, candidates: Sequence[RouteCandidate], previous: str | None
    ) -> str:
        listing = "\n".join(
            f"{i}. {c.name}: {c.hint or 'General questions and anything else.'}"
            for i, c in enumerate(candidates, 1)
        )
        earlier = _find(candidates, previous) if previous else None
        context = (
            f"\nThe previous answer in this chat came from agent {candidates.index(earlier) + 1}. "
            "Keep it as the lead for a follow-up to that answer.\n"
            if earlier is not None else ""
        )
        prompt = (
            f"Request:\n{message.strip()[:_MAX_PROMPT_CHARS]}\n\nAgents:\n{listing}\n{context}\n"
            f"Use at most {self.max_agents - 1} helpers. Answer with the JSON only."
        )
        with generation_purpose("agent_route"):
            response = await self._router.complete(
                CompletionRequest(
                    conversation=Conversation.of([Message.system(_SYSTEM), Message.user(prompt)]),
                    sampling=SamplingParams(temperature=0.0, max_output_tokens=160),
                    timeout_s=self._timeout_s,
                )
            )
        return response.text or ""


def _find(candidates: Sequence[RouteCandidate], agent_id: str | None) -> RouteCandidate | None:
    if not agent_id:
        return None
    for candidate in candidates:
        if candidate.id == agent_id:
            return candidate
    return None


def parse_answer(
    answer: str, candidates: Sequence[RouteCandidate], *, max_helpers: int
) -> tuple[RouteCandidate, tuple[RouteHelper, ...]] | None:
    """The lead and helpers the model answered, or ``None`` when the answer is not usable.

    A bare number is a lead with no helpers. A helper that repeats the lead or another helper, has
    no sub-task, or names no candidate is dropped; past ``max_helpers`` the rest are dropped.
    """
    text = answer.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{1,2}", text):
        index = int(text)
        return (candidates[index - 1], ()) if 1 <= index <= len(candidates) else None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        body = json.loads(text[start:end + 1])
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    lead = _pick(body.get("lead"), candidates)
    if lead is None:
        return None
    helpers: list[RouteHelper] = []
    seen = {lead.id}
    raw_helpers = body.get("helpers")
    for item in raw_helpers if isinstance(raw_helpers, list) else ():
        if len(helpers) >= max_helpers:
            break
        if not isinstance(item, dict):
            continue
        agent = _pick(item.get("agent"), candidates)
        task = item.get("task")
        if agent is None or agent.id in seen or not isinstance(task, str):
            continue
        task = " ".join(task.split())[:_MAX_SUBTASK_CHARS]
        if not task:
            continue
        seen.add(agent.id)
        helpers.append(RouteHelper(agent=agent, subtask=task))
    return lead, tuple(helpers)


def _pick(value: Any, candidates: Sequence[RouteCandidate]) -> RouteCandidate | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, int) and 1 <= value <= len(candidates):
        return candidates[value - 1]
    return None
