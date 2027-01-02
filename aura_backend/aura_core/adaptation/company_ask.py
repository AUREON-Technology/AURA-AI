"""Questions asked from a company's own apps (ADR-097).

The company's server asks for one signed-in person; :class:`CompanyAskService` checks the question's
scope against the company's live tools, counts it, runs the turn in the background and keeps the
answer until the server fetches it. Two requests rather than one because the caller may be a small
shop server that cannot hold a request open for a model.

**What is kept.** The question's record and the last few turns of its conversation, in the shared
cache, encrypted when this install has a key, for minutes and an hour. Nothing else: no session, no
memory, and the audit event names the person's code, the tables read and the outcome -- never the
question or the answer.

**What bounds it.** Three things, each enforced here and not by the caller: the tools the scope opens
(checked again where each read runs), a person's questions a day, and the company's questions a day.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Any, Callable, Mapping

from ..domain.caller_context import CallerContext
from ..domain.company_ask import CompanyAskScope, nothing_found, without_repeats
from ..domain.errors import (
    AuraError,
    AuthorizationError,
    ConflictError,
    DependencyUnavailableError,
    NotFoundError,
    RateLimitedError,
    ValidationError,
)
from ..domain.identifiers import CorrelationId, UserId
from ..domain.service_keys import ServiceKey
from ..observability.logging import get_logger
from ..ports.runtime import AuditEvent
from .runtime import GeneratedReadTool

__all__ = ["CompanyAskService", "DailyUse"]

logger = get_logger("adaptation.company_ask")

_P = "aura:companyask:v1:"
#: Finished records outlive the turn's own deadline by this much, so a slow poller still finds one.
_RECORD_TTL_S = 900
_CONVERSATION_TTL_S = 3600
#: Earlier questions and answers a follow-up is given, newest last.
_KEPT_TURNS = 3
_MAX_ANSWER_CHARS = 8000
#: The company's general agent: it holds every compiled tool (``planner._agents``).
_AGENT = "project"


#: A generated tool's registered name (``generated_tool_name``), with the backticks a model puts round it.
_TOOL_NAME = re.compile(r"`?\bbp(?:c_[a-z0-9]{1,8}_v)?\d+_[a-z0-9_]+`?")
#: A field's own name, ``total_amount``: lower-case words joined by underscores.
_FIELD_NAME = re.compile(r"[`'\"«]?\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b[`'\"»]?")
#: Markdown a shop's page would show as signs: emphasis, code marks and headings. A list keeps its dashes.
_EMPHASIS = re.compile(r"(\*{1,3}|_{2,3})(?=\S)(.+?)(?<=\S)\1", re.S)


def _plain(answer: str) -> str:
    """The answer as plain words, without our tools' and the system's field names, which mean nothing to a
    shop's staff. The prompt asks for that; this is for the time the model forgets."""
    arabic = re.search(r"[\u0600-\u06ff]", answer) is not None
    text = _TOOL_NAME.sub("السجلات" if arabic else "the records", answer)
    text = _EMPHASIS.sub(r"\2", _EMPHASIS.sub(r"\2", text))
    # In English the name is words already; in Arabic what it means is beside it, in brackets.
    text = _FIELD_NAME.sub("" if arabic else lambda m: m.group(0).strip("`'\"«»").replace("_", " "), text)
    text = re.sub(r"^#{1,6}\s+", "", text.replace("`", ""), flags=re.M)
    text = re.sub(r"[ \t]{2,}", " ", re.sub(r"\(\s*\)", "", text))
    return re.sub(r" +([.,،؛:])", r"\1", text).strip()


@dataclass(frozen=True, slots=True)
class DailyUse:
    """One company day: what was asked, what may be, and when the count starts again."""

    used: int
    allowed: int
    per_person: int
    resets_at: datetime


class CompanyAskService:
    def __init__(self, *, companies: Any, runtimes: Any, agents: Any, tools: Any, kernel: Any, turn: Callable[..., Any],
                 cache: Any, clock: Any, settings: Any, zone: tzinfo, audit: Any = None, cipher: Any = None) -> None:
        #: ``turn`` builds the kernel's request and ``zone`` is the company day's time zone. Both are
        #: handed in, because this layer does not reach into the core (ADR-018).
        self._companies = companies
        self._runtimes = runtimes
        self._agents = agents
        self._tools = tools
        self._kernel = kernel
        self._turn = turn
        self._zone = zone
        self._cache = cache
        self._clock = clock
        self._settings = settings
        self._audit = audit
        self._cipher = cipher if cipher is not None and getattr(cipher, "enabled", False) else None
        self._running: set[asyncio.Task] = set()

    # ---------------------------------------------------------------------------------- asking

    async def ask(self, company_id: str, *, key: ServiceKey, question: str, person: str,
                  can_read: list[str], hide: list[str], areas: list[str], language: str | None,
                  conversation: str | None, replaces: Mapping[str, list[str]] | None = None,
                  source_ip: str = "") -> dict[str, Any]:
        """Take one question and start answering it. The record :meth:`read` returns, still working."""
        company = await self._companies.find(company_id)
        if company is None or not company.serves:
            raise NotFoundError("company not found")
        text = (question or "").strip()
        if not text:
            raise ValidationError("the question is empty", details={"field": "question"})
        scope = CompanyAskScope(company=company.id, company_name=company.name, person=person,
                                tables=frozenset(can_read), hidden=frozenset(hide), areas=tuple(areas),
                                timezone=self._settings.timezone, week_start=self._settings.week_start,
                                replaces=replaces or {})
        agent, tools, capabilities = await self._open_tools(company, scope)
        earlier = await self._earlier(scope, conversation)
        left = await self._count(scope)
        record = {
            "id": f"q_{secrets.token_hex(12)}", "status": "working", "person": scope.person,
            "conversation": conversation if earlier else f"c_{secrets.token_hex(12)}",
            "asked_at": self._clock.now().isoformat(), "left_today": left,
        }
        try:
            await self._save(company.id, record)
        except BaseException:
            await self._give_back(scope)
            raise
        task = asyncio.get_running_loop().create_task(self._answer(
            record, scope, text, agent=agent, tools=tools, capabilities=capabilities, language=language,
            earlier=earlier, key=key, source_ip=source_ip))
        self._running.add(task)  # the loop keeps only a weak reference to a task
        task.add_done_callback(self._running.discard)
        return self._public(record)

    async def read(self, company_id: str, question_id: str, *, person: str) -> dict[str, Any]:
        """The question's record, for the person it was asked for. Anyone else's reads as missing."""
        record = await self._load(company_id, question_id)
        if record is None or not secrets.compare_digest(str(record["person"]).encode(), person.encode()):
            raise NotFoundError("question not found")
        if record["status"] == "working":
            waited = (self._clock.now() - datetime.fromisoformat(record["asked_at"])).total_seconds()
            if waited > self._settings.answer_timeout_s + 30:
                # Its worker stopped (a deploy, a crash) before it could say so.
                record = {**record, "status": "failed", "reason": "interrupted"}
        return self._public(record)

    async def use_today(self, company_id: str) -> DailyUse:
        """The company's count for today, for the console."""
        raw = await self._cache.get(self._day_key(company_id))
        return DailyUse(used=max(0, int(raw or 0)), allowed=self._settings.company_daily,
                        per_person=self._settings.person_daily, resets_at=self._resets_at())

    async def close(self) -> None:
        """Stop what is running; each question is marked as not answered and its count given back."""
        for task in tuple(self._running):
            task.cancel()
        if self._running:
            await asyncio.gather(*self._running, return_exceptions=True)

    # ---------------------------------------------------------------------------------- tools

    async def _open_tools(self, company: Any, scope: CompanyAskScope) -> tuple[str, frozenset[str], tuple[str, ...]]:
        """The agent that answers, the tools this scope opens, and the capabilities they need."""
        await self._runtimes.get(company.id)
        specs = self._agents.generated(company.id)
        if not specs:
            raise ConflictError("this company has no live blueprint yet", details={"company": company.id})
        agent = next((s for s in specs if s.id.endswith(f"_{_AGENT}")), specs[0])
        reads: dict[str, Any] = {}
        for name in sorted(agent.allowed_tools or ()):
            try:
                tool = self._tools.get(name)
            except AuraError:  # a grant can name a tool this process has retired
                continue
            if not isinstance(tool, GeneratedReadTool):
                continue
            narrowed = scope.narrow(tool.template)
            if narrowed is not None:
                reads[name] = narrowed.sql
        old = scope.stood_in_for((s.schema, s.table) for s in reads.values())
        reads = {n: s for n, s in reads.items() if not (s.schema == "public" and s.table in old
                                                        or f"{s.schema}.{s.table}" in old)}
        open_names = frozenset(reads) - without_repeats(reads)
        if not open_names:
            raise AuthorizationError("none of the areas this person may open can be read here",
                                     details={"reason": "no_open_areas"})
        needed = {company.capability, *agent.required_capabilities}
        needed |= {cap for name in open_names if (cap := self._tools.spec(name).required_capability)}
        return agent.id, open_names, tuple(sorted(needed))

    def _tables(self, names: Any) -> list[str]:
        """The tables behind the tools that ran, in the order first used."""
        found: list[str] = []
        for name in names:
            try:
                tool = self._tools.get(name)
            except AuraError:
                continue
            if isinstance(tool, GeneratedReadTool) and tool.template.sql is not None:
                select = tool.template.sql
                found.append(select.table if select.schema == "public" else f"{select.schema}.{select.table}")
        return list(dict.fromkeys(found))

    # --------------------------------------------------------------------------------- answering

    async def _answer(self, record: dict[str, Any], scope: CompanyAskScope, question: str, *, agent: str,
                      tools: frozenset[str], capabilities: tuple[str, ...], language: str | None,
                      earlier: list[Mapping[str, str]], key: ServiceKey, source_ip: str) -> None:
        outcome, reason, tables, turn_id, counted = "failed", "error", [], "", False
        answer = ""
        try:
            turn = self._turn(
                message=question, user_id=UserId(f"{key.principal_id}:{scope.person}"), agent=agent,
                correlation_id=CorrelationId.new(), use_knowledge=False, use_memory=False, use_tools=True,
                capabilities=capabilities, delegated_tool_grant=tools, company_scope=scope,
                caller_context=self._context(earlier), preferred_language=language,
                # A follow-up ("and the small size?") names nothing the planner could look for.
                planner_background="\n".join(c.text.raw() for c in self._context(earlier)),
                timezone=self._settings.timezone, temperature=0.1,
            )
            result = await asyncio.wait_for(self._kernel.run(turn), timeout=self._settings.answer_timeout_s)
            turn_id = result.telemetry.turn_id.value
            answer = _plain((result.text or "").strip())[:_MAX_ANSWER_CHARS]
            tables = self._tables(t.name for t in result.telemetry.tools if t.ok)
            if result.telemetry.outcome.value in ("success", "degraded") and answer:
                outcome, reason = "answered", ""
                # An answer that could not say what was asked is shown, and costs the person nothing.
                counted = result.telemetry.outcome.value == "success" and not nothing_found(scope.reads)
            else:
                reason = "busy" if result.telemetry.outcome.value in ("rate_limited", "budget_exceeded") else "error"
        except asyncio.TimeoutError:
            reason = "too_long"
        except asyncio.CancelledError:
            reason = "interrupted"
        except Exception:
            logger.exception("a company question failed", extra={"company": scope.company, "question": record["id"]})
        done = {**record, "status": outcome, "answered_at": self._clock.now().isoformat()}
        if outcome == "answered":
            done.update(answer=answer, read=tables)
            await self._remember(scope, record["conversation"], earlier, question, answer)
        else:
            done.update(reason=reason)
        done["counted"] = counted
        if not counted:
            await self._give_back(scope)
            done["left_today"] = record["left_today"] + 1
        try:
            await self._save(scope.company, done)
        except Exception:
            logger.warning("could not keep a company answer", extra={"question": record["id"]}, exc_info=True)
        await self._record(key, scope, record["id"], outcome, tables, reason, turn_id, source_ip)

    @staticmethod
    def _context(earlier: list[Mapping[str, str]]) -> tuple[CallerContext, ...]:
        return tuple(
            CallerContext.of(id=f"earlier-{i}", source="this conversation",
                             text=f"They asked: {t['question'][:500]}\nThe answer was: {t['answer'][:1400]}")
            for i, t in enumerate(earlier, 1))

    async def _record(self, key: ServiceKey, scope: CompanyAskScope, question_id: str, outcome: str,
                      tables: list[str], reason: str, turn_id: str, source_ip: str) -> None:
        # The dates, the kinds and the row counts, so a wrong figure can be traced. Never a row's value.
        logger.info("company question", extra={"company": scope.company, "question": question_id,
                                               "outcome": outcome, "reads": scope.reads[:20]})
        if self._audit is None:
            return
        try:
            await self._audit.record(AuditEvent(
                action="service.company_ask", actor=key.name, actor_role="Service", outcome=outcome,
                resource=f"company:{scope.company}", source_ip=source_ip,
                detail={"key_id": key.key_id, "question_id": question_id, "person": scope.person, "read": tables,
                        "open_tables": len(scope.tables), "hidden_columns": len(scope.hidden),
                        "reason": reason, "turn_id": turn_id},
            ))
        except Exception:
            logger.warning("company question audit write failed", exc_info=True)

    # ------------------------------------------------------------------------------ daily counts

    def _now(self) -> datetime:
        return self._clock.now().astimezone(self._zone)

    def _resets_at(self) -> datetime:
        tomorrow = (self._now() + timedelta(days=1)).date()
        return datetime.combine(tomorrow, datetime.min.time(), tzinfo=self._zone)

    def _day_key(self, company_id: str, person: str | None = None) -> str:
        day = f"{_P}{company_id}:day:{self._now():%Y%m%d}"
        return day if person is None else f"{day}:person:{person}"

    async def _count(self, scope: CompanyAskScope) -> int:
        """Count this question, or refuse it. What the person has left today."""
        ttl = 2 * 86_400
        try:
            mine = await self._cache.incr(self._day_key(scope.company, scope.person), ttl_s=ttl)
            if mine > self._settings.person_daily:
                await self._cache.incr(self._day_key(scope.company, scope.person), ttl_s=ttl, amount=-1)
                raise self._limit("person", self._settings.person_daily)
            all_of_them = await self._cache.incr(self._day_key(scope.company), ttl_s=ttl)
            if all_of_them > self._settings.company_daily:
                await self._give_back(scope)
                raise self._limit("company", self._settings.company_daily)
        except RateLimitedError:
            raise
        except Exception as exc:
            # A limit that cannot be counted is not "no limit".
            raise DependencyUnavailableError("questions cannot be counted right now", dependency="cache") from exc
        return min(self._settings.person_daily - mine, self._settings.company_daily - all_of_them)

    async def _give_back(self, scope: CompanyAskScope) -> None:
        for person in (scope.person, None):
            try:
                await self._cache.incr(self._day_key(scope.company, person), ttl_s=2 * 86_400, amount=-1)
            except Exception:
                logger.warning("could not give a company question back", exc_info=True)

    def _limit(self, scope: str, allowed: int) -> RateLimitedError:
        resets = self._resets_at()
        wait = max(1, int((resets - self._now()).total_seconds()))
        return RateLimitedError("today's questions are used", retry_after=wait, details={
            "reason": "daily_limit", "scope": scope, "allowed": allowed, "resets_at": resets.isoformat()})

    # ---------------------------------------------------------------------------------- storage

    async def _put(self, key: str, value: Any, ttl_s: int) -> None:
        body = json.dumps(value, ensure_ascii=False)
        if self._cipher is not None:
            body = self._cipher.encrypt(body, context=key)
        await self._cache.set(key, body.encode("utf-8"), ttl_s=ttl_s)

    async def _fetch(self, key: str) -> Any:
        raw = await self._cache.get(key)
        if raw is None:
            return None
        try:
            body = raw.decode("utf-8")
            return json.loads(self._cipher.decrypt(body, context=key) if self._cipher is not None else body)
        except Exception:
            logger.warning("a kept company question could not be read", exc_info=True)
            return None

    async def _save(self, company_id: str, record: Mapping[str, Any]) -> None:
        await self._put(f"{_P}{company_id}:q:{record['id']}", record, _RECORD_TTL_S)

    async def _load(self, company_id: str, question_id: str) -> dict[str, Any] | None:
        return await self._fetch(f"{_P}{company_id}:q:{question_id}")

    @staticmethod
    def _conversation_key(scope: CompanyAskScope, conversation: str) -> str:
        # The scope is in the key: a person whose access changed starts afresh, so an answer given
        # under the old access is never read back into the new one.
        return f"{_P}{scope.company}:c:{scope.fingerprint}:{conversation}"

    async def _earlier(self, scope: CompanyAskScope, conversation: str | None) -> list[Mapping[str, str]]:
        if not conversation:
            return []
        found = await self._fetch(self._conversation_key(scope, conversation))
        return found if isinstance(found, list) else []

    async def _remember(self, scope: CompanyAskScope, conversation: str, earlier: list[Mapping[str, str]],
                        question: str, answer: str) -> None:
        kept = [*earlier, {"question": question, "answer": answer}][-_KEPT_TURNS:]
        try:
            await self._put(self._conversation_key(scope, conversation), kept, _CONVERSATION_TTL_S)
        except Exception:
            logger.warning("could not keep a company conversation", exc_info=True)

    def _public(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """The record as the company's server sees it, with every field always there."""
        return {
            "id": record["id"], "status": record["status"], "conversation": record["conversation"],
            "asked_at": record["asked_at"], "answered_at": record.get("answered_at"),
            "answer": record.get("answer"), "read": list(record.get("read") or ()),
            "reason": record.get("reason") or None, "counted": bool(record.get("counted", True)),
            "left_today": max(0, int(record["left_today"])),
            "resets_at": self._resets_at().isoformat(),
        }
