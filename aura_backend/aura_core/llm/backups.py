"""Chat backups: who answers a chat when the main provider cannot, and what they may spend.

Owner decision 2026-12-24 (``docs/plans/chat-backups_plan.md``): chat had one provider, so the day
its request limit ran out every chat failed. ``AURA_CHAT_BACKUPS`` names the providers that may
take over, in order. It amends two earlier decisions that kept those providers to coding work, and
it does that *without* touching their ``WORKLOADS``/``POOLS`` fence: only this list lets a fenced
provider answer a chat, only for the answer itself, and never with private content.

Two kinds of backup, told apart by what the provider already declares:

* **paid** -- a third party (``ProviderCapabilities.third_party``). It receives at most ``INTERNAL``
  content for a chat, whatever ceiling its slot was given for coding work. What the paid backups
  spend is counted in dollars in one shared place and stops at ``AURA_CHAT_BACKUP_DAILY_USD``. At
  0, the default, they are not chat backups at all, so naming them changes nothing until an amount
  is set.
* **own** -- a model AURA runs itself. Free, but assumed small and slow: always tried last, for
  typed chats only, with its own timeout (``AURA_PROVIDER_<NAME>_TIMEOUT_S``). A provider listed as
  an own backup serves nothing else.

**The split.** The first paid backup in the list goes first. A later one takes a chat once the first
is far enough ahead in dollars to pay for it, so both end the day having cost about the same. The
limit is shared rather than halved: when one of them is down, the other may use all of it.

**The money is counted before it is spent.** :meth:`ChatBackups.reserve` adds the most a request can
cost to the shared total and gives it back if that passes the limit; :meth:`ChatBackups.settle`
replaces the estimate with what the provider reported. A provider that thinks beyond the answer it
was asked for can end slightly above its estimate, so the day can pass the limit by about one
answer. When the shared store is unreachable each process keeps to its own part of the limit.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from ..domain.llm import CompletionRequest, ProviderCapabilities, WorkloadClass, WorkloadHint

__all__ = [
    "ANSWER_PURPOSES", "BackupReservation", "CHAT_WORKLOADS", "ChatBackups", "OWN", "PAID",
    "seconds_to_utc_midnight",
]

logger = logging.getLogger(__name__)

PAID = "paid"
OWN = "own"

#: The workloads that are a person chatting.
CHAT_WORKLOADS = frozenset({WorkloadClass.INTERACTIVE, WorkloadClass.VOICE})
#: The generations a backup may serve: the answer, and its one schema repair. A helper step (which
#: agent, which skill, a plan) falls back to word matching instead, so a message costs one paid call.
ANSWER_PURPOSES = frozenset({"answer", "repair"})
#: Output length assumed when comparing what a chat would cost, not when reserving for it.
_TYPICAL_OUTPUT_TOKENS = 300
#: A price above this per 1,000 tokens ($100 per million) is a per-million price typed into a
#: per-1,000 setting. Counting with it would close the day after one chat, so the slot is left out.
_IMPLAUSIBLE_USD_PER_1K = 0.1
_KEY_PREFIX = "llm:chat-backup:v1"
_KEY_TTL_S = 2 * 86_400
_REFRESH_S = 1.0


def _micros(usd: float) -> int:
    return max(0, math.ceil(usd * 1_000_000))


def seconds_to_utc_midnight(now: float) -> float:
    return (int(now // 86_400) + 1) * 86_400 - now


@dataclass(slots=True)
class BackupReservation:
    """Dollars counted for one paid request, until what it really cost is known."""

    provider: str
    day: str
    micros: int
    shared: bool = False
    settled: bool = False


@dataclass(slots=True)
class _Day:
    day: str = ""
    #: What each backup has spent today, as far as this process knows (the shared figure).
    spent: dict[str, int] = field(default_factory=dict)
    #: What this process spent itself: its part of the limit while the store is unreachable.
    here: int = 0
    #: Spent while the store was unreachable, to be added to the shared count when it is back.
    owed: dict[str, int] = field(default_factory=dict)


class ChatBackups:
    def __init__(
        self,
        names: Sequence[str] = (),
        *,
        daily_usd: float = 0.0,
        timeouts: Mapping[str, float] | None = None,
        wall: Callable[[], float] | None = None,
        store: Any = None,
        processes: int = 1,
        metrics: Any = None,
    ) -> None:
        self._names = tuple(dict.fromkeys(names))
        self._limit = _micros(daily_usd)
        self._timeouts = dict(timeouts or {})
        self._wall = wall or time.time
        self._store = store
        self._processes = max(1, processes)
        self._metrics = metrics
        self._caps: dict[str, ProviderCapabilities] = {}
        self._roles: dict[str, str] = {}
        #: Why a listed provider is not in use, for the boot log and the status page.
        self.problems: dict[str, str] = {}
        self._day = _Day()
        self._refreshed_at: float | None = None
        self._pending: set[asyncio.Task[Any]] = set()

    def bind(self, capabilities: Mapping[str, ProviderCapabilities]) -> None:
        """Learn the providers' own declarations. Called once, by the router that owns them.

        A name that cannot be used is left out with a warning rather than refused: a wrong backup
        setting must not stop the service that the backup exists to keep answering.
        """
        self._caps = {n: capabilities[n] for n in self._names if n in capabilities}
        self._roles.clear()
        self.problems.clear()
        for name in self._names:
            caps = self._caps.get(name)
            if caps is None:
                self.problems[name] = "not a configured provider"
            elif not caps.is_generative:
                self.problems[name] = "not a chat model"
            elif not caps.third_party:
                self._roles[name] = OWN
            elif self._limit <= 0:
                self.problems[name] = "off until AURA_CHAT_BACKUP_DAILY_USD is set"
            elif caps.cost_per_1k_input_usd <= 0 or caps.cost_per_1k_output_usd <= 0:
                self.problems[name] = "no price declared (COST_INPUT and COST_OUTPUT)"
            elif max(caps.cost_per_1k_input_usd, caps.cost_per_1k_output_usd) > _IMPLAUSIBLE_USD_PER_1K:
                self.problems[name] = "price looks like USD per million tokens; COST_* is per 1,000"
            else:
                self._roles[name] = PAID
        for name, problem in self.problems.items():
            logger.warning("chat backup not in use", extra={"provider": name, "problem": problem})

    # -- which providers, for which request ------------------------------------------------

    @property
    def third_party_in_use(self) -> bool:
        """Whether a chat may go to a provider that must not see private content."""
        return PAID in self._roles.values()

    def is_own(self, name: str) -> bool:
        return self._roles.get(name) == OWN

    def roles(self, request: CompletionRequest, hint: WorkloadHint) -> Mapping[str, str]:
        """The backups in play for ``request``: none unless it is a person's chat that is free to
        go to any provider (it pinned no model and did not require a local one)."""
        if (
            not self._roles or hint.workload not in CHAT_WORKLOADS
            or request.pinned_provider is not None or request.require_local
        ):
            return {}
        return self._roles

    def refusal(
        self, name: str, *, hint: WorkloadHint, purpose: str | None, worst_case_usd: float
    ) -> str | None:
        """Why this backup may not serve this generation, or ``None``. ``purpose=None`` asks on
        behalf of an answer (the kernel's own planning probes)."""
        if purpose is not None and purpose not in ANSWER_PURPOSES:
            return "backup_answers_only"
        if self._roles.get(name) == OWN:
            return "backup_text_only" if hint.workload is WorkloadClass.VOICE else None
        self._roll()
        if sum(self._day.spent.values()) + _micros(worst_case_usd) > self._limit:
            return "backup_budget"
        return None

    def order(self, names: Sequence[str], prompt_tokens: Mapping[str, int]) -> tuple[str, ...]:
        """``names`` in the order to try them: paid ones by the split, then AURA's own."""
        listed = [n for n in self._names if n in names]
        paid = [n for n in listed if self._roles.get(n) == PAID]
        own = [n for n in listed if self._roles.get(n) == OWN]
        if len(paid) > 1:
            self._roll()
            first = paid[0]
            for name in paid[1:]:
                cost = _micros(
                    self._caps[name].projected_cost_usd(
                        prompt_tokens.get(name, 0), _TYPICAL_OUTPUT_TOKENS
                    )
                )
                if self._day.spent.get(name, 0) + cost <= self._day.spent.get(first, 0):
                    first = name
            paid = [first, *(n for n in paid if n != first)]
        return (*paid, *own)

    def timeout_s(self, name: str) -> float | None:
        """An own backup's own deadline: it is slower than the request's was sized for."""
        return self._timeouts.get(name) if self.is_own(name) else None

    # -- money -----------------------------------------------------------------------------

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self._wall()))

    def _roll(self) -> None:
        today = self._today()
        if self._day.day != today:
            self._day = _Day(day=today)

    @staticmethod
    def _total_key(day: str) -> str:
        return f"{_KEY_PREFIX}:{day}:total"

    @staticmethod
    def _name_key(day: str, name: str) -> str:
        return f"{_KEY_PREFIX}:{day}:{name}"

    async def refresh(self) -> None:
        """Re-read what the other processes have spent, at most once a second. Best effort."""
        if self._store is None or not self.third_party_in_use:
            return
        now = self._wall()
        if self._refreshed_at is not None and 0 <= now - self._refreshed_at < _REFRESH_S:
            return
        self._refreshed_at = now
        self._roll()
        state = self._day
        keys = {self._name_key(state.day, n): n for n, r in self._roles.items() if r == PAID}
        try:
            found = await self._store.get_many(list(keys))
        except Exception:  # the Cache port's contract: never fail a turn on it
            return
        for key, raw in (found or {}).items():
            state.spent[keys[key]] = max(0, int(raw))

    async def reserve(self, name: str, worst_case_usd: float) -> BackupReservation | None:
        """Count the most this request can cost, or ``None`` when the day's limit has no room."""
        if self._roles.get(name) != PAID:
            return BackupReservation(provider=name, day="", micros=0, settled=True)
        self._roll()
        state = self._day
        micros = _micros(worst_case_usd)
        if self._store is not None:
            owed = sum(state.owed.values())
            try:
                total = await self._store.incr(
                    self._total_key(state.day), amount=micros + owed, ttl_s=_KEY_TTL_S
                )
            except Exception:
                logger.warning("chat backup spending is not shared: the cache is unreachable")
                return self._reserve_here(state, name, micros, self._limit // self._processes)
            owed_by, state.owed = state.owed, {}
            for other, amount in owed_by.items():
                await self._add(state, other, amount, total=False)
            if total > self._limit:
                await self._add(state, None, -micros)
                self._count(name, "backup_budget")
                return None
            await self._add(state, name, micros, total=False)
            state.here += micros
            return BackupReservation(provider=name, day=state.day, micros=micros, shared=True)
        return self._reserve_here(state, name, micros, self._limit)

    def _reserve_here(
        self, state: _Day, name: str, micros: int, limit: int
    ) -> BackupReservation | None:
        if state.here + micros > limit:
            self._count(name, "backup_budget")
            return None
        state.here += micros
        state.spent[name] = state.spent.get(name, 0) + micros
        if self._store is not None:
            state.owed[name] = state.owed.get(name, 0) + micros
        return BackupReservation(provider=name, day=state.day, micros=micros)

    def settle(self, reservation: BackupReservation | None, actual_usd: float | None) -> None:
        """Replace the estimate with the real cost. ``None`` keeps the estimate, the careful
        choice when a call was cut off and nothing was reported."""
        if reservation is None or reservation.settled:
            return
        reservation.settled = True
        if actual_usd is None:
            return
        delta = _micros(actual_usd) - reservation.micros
        state = self._day
        if not delta or state.day != reservation.day:
            return
        name = reservation.provider
        state.here = max(0, state.here + delta)
        state.spent[name] = max(0, state.spent.get(name, 0) + delta)
        if self._store is None:
            return
        if not reservation.shared:
            if name in state.owed:
                state.owed[name] += delta
                return
            # Its estimate was already added to the shared count when the store came back.
        try:
            task = asyncio.get_running_loop().create_task(self._add(state, name, delta))
        except RuntimeError:
            return
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _add(self, state: _Day, name: str | None, micros: int, *, total: bool = True) -> None:
        """Add to the shared counters and learn the provider's new figure. Best effort."""
        try:
            if total:
                await self._store.incr(self._total_key(state.day), amount=micros, ttl_s=_KEY_TTL_S)
            if name is not None:
                value = await self._store.incr(
                    self._name_key(state.day, name), amount=micros, ttl_s=_KEY_TTL_S
                )
                state.spent[name] = max(0, int(value))
        except Exception:
            logger.warning("chat backup spending could not be shared", extra={"provider": name})

    async def flush(self) -> None:
        """Wait for pending writes. For tests and orderly shutdown."""
        if self._pending:
            await asyncio.gather(*list(self._pending), return_exceptions=True)

    # -- reporting -------------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """For the operator's status page: the order, today's spending and what is not in use."""
        self._roll()
        now = self._wall()
        return {
            "order": list(self._names),
            "daily_limit_usd": self._limit / 1_000_000,
            "spent_today_usd": round(sum(self._day.spent.values()) / 1_000_000, 6),
            "resets_at": datetime.fromtimestamp(
                now + seconds_to_utc_midnight(now), tz=timezone.utc
            ).isoformat(),
            "providers": {
                name: {
                    "role": self._roles.get(name),
                    "spent_today_usd": round(self._day.spent.get(name, 0) / 1_000_000, 6),
                    "problem": self.problems.get(name),
                }
                for name in self._names
            },
        }

    def _count(self, name: str, reason: str) -> None:
        counter = getattr(self._metrics, "llm_quota_events_total", None)
        if counter is None:
            return
        try:
            counter.labels(provider=name, reason=reason).inc()
        except Exception:  # pragma: no cover - a metric never fails a routing decision
            pass
