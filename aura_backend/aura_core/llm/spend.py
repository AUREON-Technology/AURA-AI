"""What each paid provider may cost per day, over everything AURA uses it for.

Owner decision 2026-12-24 (``docs/plans/chat-backups_plan.md``): a provider with
``AURA_PROVIDER_<NAME>_DAILY_USD`` set stops at that amount per UTC day. The router asks here before
every request it sends, so chats, coding work, planning and background jobs all count, in every process
that shares the cache. A provider without the setting has no cap and is not touched.

**Counted before it is spent.** :meth:`DailySpend.reserve` adds the most a request can cost to the shared
count and gives it back if that passes the cap; :meth:`DailySpend.settle` replaces the estimate with what
the provider reported. So the last request of a day is refused when it *could* pass the cap, even if it
would have cost less. A cut-off request keeps its estimate: it may still have been billed.

**A cap that cannot be kept refuses.** With no price declared, or one that is plainly in the wrong unit,
nothing can be counted, so a capped provider is not used at all and says why on the status page. When the
shared store is unreachable, each process keeps to its own part of the cap.

**One account, several models.** A model offered in the picker (``AURA_PICKER_MODELS``) is billed to the
provider it is set up like, so it counts towards that provider's cap (``accounts``) and has none of its
own. What people pick by name is also counted by itself and may use at most ``picks_share`` of the cap,
so a day of picks can never leave coding and the chat backups with nothing.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from ..domain.llm import ProviderCapabilities

__all__ = ["DailySpend", "SpendReservation", "seconds_to_utc_midnight"]

logger = logging.getLogger(__name__)

#: A price above this per 1,000 tokens ($100 per million) is a per-million price typed into a
#: per-1,000 setting. Counting with it would close the day after one request.
_IMPLAUSIBLE_USD_PER_1K = 0.1
_KEY_PREFIX = "llm:spend:v1"
_KEY_TTL_S = 2 * 86_400
_REFRESH_S = 1.0
#: Suffix of the counter for the part of a provider's cap that people's picks used.
_PICKS = ":picks"


def _micros(usd: float) -> int:
    return max(0, math.ceil(usd * 1_000_000))


def seconds_to_utc_midnight(now: float) -> float:
    return (int(now // 86_400) + 1) * 86_400 - now


@dataclass(slots=True)
class SpendReservation:
    """Dollars counted for one request, until what it really cost is known."""

    provider: str
    day: str
    micros: int
    shared: bool = False
    settled: bool = False
    #: The same request's count against the part of the cap that picks may use.
    picks: "SpendReservation | None" = None


@dataclass(slots=True)
class _Day:
    day: str = ""
    #: What each capped provider has cost today, as far as this process knows (the shared figure).
    spent: dict[str, int] = field(default_factory=dict)
    #: What this process spent itself: its part of the cap while the store is unreachable.
    here: dict[str, int] = field(default_factory=dict)
    #: Spent while the store was unreachable, to be added to the shared count when it is back.
    owed: dict[str, int] = field(default_factory=dict)


class DailySpend:
    def __init__(
        self,
        caps_usd: Mapping[str, float] | None = None,
        *,
        wall: Callable[[], float] | None = None,
        store: Any = None,
        processes: int = 1,
        metrics: Any = None,
        accounts: Mapping[str, str] | None = None,
        picks_share: float = 1.0,
    ) -> None:
        self._caps = {name: _micros(usd) for name, usd in (caps_usd or {}).items() if usd > 0}
        #: Which provider's cap each picker model counts towards. Any other provider is its own.
        self._accounts = dict(accounts or {})
        if picks_share < 1.0:
            self._caps |= {
                f"{name}{_PICKS}": int(cap * max(0.0, picks_share)) for name, cap in self._caps.items()
            }
        self._wall = wall or time.time
        self._store = store
        self._processes = max(1, processes)
        self._metrics = metrics
        #: Why a capped provider cannot be used: its cost cannot be counted.
        self.problems: dict[str, str] = {}
        self._day = _Day()
        self._refreshed_at: float | None = None
        self._pending: set[asyncio.Task[Any]] = set()

    def bind(self, capabilities: Mapping[str, ProviderCapabilities]) -> None:
        """Check the capped providers' prices. Called once, by the router that owns them."""
        self.problems.clear()
        for name, caps in capabilities.items():
            if not self.capped(name):
                continue
            prices = (caps.cost_per_1k_input_usd, caps.cost_per_1k_output_usd)
            if min(prices) <= 0:
                self.problems[name] = "daily cap set but no price declared (COST_INPUT and COST_OUTPUT)"
            elif max(prices) > _IMPLAUSIBLE_USD_PER_1K:
                self.problems[name] = "price looks like USD per million tokens; COST_* is per 1,000"
        for name, problem in self.problems.items():
            logger.error("provider not used: its daily cap cannot be kept",
                         extra={"provider": name, "problem": problem})

    # -- decisions -------------------------------------------------------------------------

    def _account(self, name: str) -> str:
        return self._accounts.get(name, name)

    def _counters(self, name: str, pick: bool) -> tuple[str, ...]:
        """The counts a request to ``name`` goes against: its account's, and for a pick also the
        part of that account picks may use. Empty for a provider with no cap."""
        account = self._account(name)
        if account not in self._caps:
            return ()
        picks = f"{account}{_PICKS}"
        return (account, picks) if pick and picks in self._caps else (account,)

    def capped(self, name: str) -> bool:
        return self._account(name) in self._caps

    def refusal(self, name: str, worst_case_usd: float, *, pick: bool = False) -> str | None:
        """Why ``name`` may not be sent a request that can cost this much, or ``None``. ``pick``:
        a person chose this model by name."""
        counters = self._counters(name, pick)
        if not counters:
            return None
        if name in self.problems:
            return "daily_budget_unpriced"
        self._roll()
        micros = _micros(worst_case_usd)
        if any(self._day.spent.get(c, 0) + micros > self._caps[c] for c in counters):
            return "daily_budget"
        return None

    def room_usd(self, name: str, *, pick: bool = False) -> float | None:
        """What is left of today's cap for ``name``, or ``None`` when it has none. A large prompt is cut
        to what this still pays for instead of being refused (ADR-089)."""
        counters = self._counters(name, pick)
        if not counters:
            return None
        self._roll()
        return max(0, min(self._caps[c] - self._day.spent.get(c, 0) for c in counters)) / 1_000_000

    def share_used(self, name: str, extra_usd: float = 0.0) -> float:
        """How much of its cap ``name`` has used today, 0 to 1, after ``extra_usd`` more."""
        self._roll()
        name = self._account(name)
        cap = self._caps.get(name)
        return (self._day.spent.get(name, 0) + _micros(extra_usd)) / cap if cap else 0.0

    def now(self) -> float:
        return self._wall()

    def wait_s(self) -> float:
        """Seconds until every cap starts again."""
        return seconds_to_utc_midnight(self._wall())

    # -- counting --------------------------------------------------------------------------

    def _roll(self) -> None:
        today = time.strftime("%Y-%m-%d", time.gmtime(self._wall()))
        if self._day.day != today:
            self._day = _Day(day=today)

    @staticmethod
    def _key(day: str, name: str) -> str:
        return f"{_KEY_PREFIX}:{day}:{name}"

    async def refresh(self) -> None:
        """Re-read what the other processes have spent, at most once a second. Best effort."""
        if self._store is None or not self._caps:
            return
        now = self._wall()
        if self._refreshed_at is not None and 0 <= now - self._refreshed_at < _REFRESH_S:
            return
        self._refreshed_at = now
        self._roll()
        state = self._day
        keys = {self._key(state.day, name): name for name in self._caps}
        try:
            found = await self._store.get_many(list(keys))
            for key, raw in (found or {}).items():
                state.spent[keys[key]] = max(0, int(raw)) + state.owed.get(keys[key], 0)
        except Exception:  # the Cache port's contract: never fail a turn on it
            return

    async def reserve(
        self, name: str, worst_case_usd: float, *, pick: bool = False
    ) -> SpendReservation | None:
        """Count the most this request can cost, or ``None`` when the cap has no room for it."""
        counters = self._counters(name, pick)
        if not counters:
            return SpendReservation(provider=name, day="", micros=0, settled=True)
        if name in self.problems:
            return None
        whole = await self._reserve(counters[0], worst_case_usd)
        if whole is None or len(counters) == 1:
            return whole
        try:
            whole.picks = await self._reserve(counters[1], worst_case_usd)
        finally:
            if whole.picks is None:
                self.settle(whole, 0.0)
        if whole.picks is None:
            await self.flush()  # given back before anyone is told, so the next request sees the room
            return None
        return whole

    async def _reserve(self, name: str, worst_case_usd: float) -> SpendReservation | None:
        cap = self._caps[name]
        self._roll()
        state = self._day
        micros = _micros(worst_case_usd)
        if self._store is None:
            return self._reserve_here(state, name, micros, cap)
        owed = state.owed.get(name, 0)
        try:
            total = await self._store.incr(
                self._key(state.day, name), amount=micros + owed, ttl_s=_KEY_TTL_S
            )
        except Exception:
            logger.warning("provider spending is not shared: the cache is unreachable",
                           extra={"provider": name})
            return self._reserve_here(state, name, micros, cap // self._processes)
        if owed:
            state.owed[name] = state.owed.get(name, 0) - owed
        state.spent[name] = max(0, int(total))
        if total > cap:
            await self._add(state, name, -micros)
            self._count(name)
            return None
        state.here[name] = state.here.get(name, 0) + micros
        return SpendReservation(provider=name, day=state.day, micros=micros, shared=True)

    def _reserve_here(
        self, state: _Day, name: str, micros: int, limit: int
    ) -> SpendReservation | None:
        if state.here.get(name, 0) + micros > limit:
            self._count(name)
            return None
        state.here[name] = state.here.get(name, 0) + micros
        state.spent[name] = state.spent.get(name, 0) + micros
        if self._store is not None:
            state.owed[name] = state.owed.get(name, 0) + micros
        return SpendReservation(provider=name, day=state.day, micros=micros)

    def settle(self, reservation: SpendReservation | None, actual_usd: float | None) -> None:
        """Replace the estimate with the real cost. ``None`` keeps the estimate, the careful
        choice when a request was cut off and nothing was reported."""
        if reservation is None or reservation.settled:
            return
        reservation.settled = True
        self.settle(reservation.picks, actual_usd)
        if actual_usd is None:
            return
        delta = _micros(actual_usd) - reservation.micros
        if not delta:
            return
        name, state = reservation.provider, self._day
        if state.day == reservation.day:
            state.here[name] = max(0, state.here.get(name, 0) + delta)
            state.spent[name] = max(0, state.spent.get(name, 0) + delta)
            if not reservation.shared and self._store is not None and state.owed.get(name):
                state.owed[name] += delta
                return
        if self._store is None:
            return
        # A request that ran past midnight is corrected on the day it was counted.
        try:
            task = asyncio.get_running_loop().create_task(
                self._add(state, name, delta, day=reservation.day)
            )
        except RuntimeError:
            return
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    async def _add(self, state: _Day, name: str, micros: int, *, day: str | None = None) -> None:
        """Add to the shared count and learn the new figure. Best effort."""
        day = day or state.day
        try:
            value = await self._store.incr(self._key(day, name), amount=micros, ttl_s=_KEY_TTL_S)
            if day == state.day:
                state.spent[name] = max(0, int(value))
        except Exception:
            logger.warning("provider spending could not be shared", extra={"provider": name})

    async def flush(self) -> None:
        """Wait for pending writes. For tests and orderly shutdown."""
        if self._pending:
            await asyncio.gather(*list(self._pending), return_exceptions=True)

    # -- reporting -------------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        """For the operator's status page: each capped provider's amount and today's use of it."""
        self._roll()
        now = self._wall()
        return {
            "resets_at": datetime.fromtimestamp(
                now + seconds_to_utc_midnight(now), tz=timezone.utc
            ).isoformat(),
            "providers": {
                name: {
                    "daily_cap_usd": cap / 1_000_000,
                    "spent_today_usd": round(self._day.spent.get(name, 0) / 1_000_000, 6),
                    "problem": self.problems.get(name),
                    **self._picks_view(name),
                }
                for name, cap in self._caps.items()
                if not name.endswith(_PICKS)
            },
        }

    def _picks_view(self, name: str) -> dict[str, float]:
        """The part of ``name``'s cap that people's picks may use, and have used, when it is limited."""
        cap = self._caps.get(f"{name}{_PICKS}")
        if cap is None:
            return {}
        spent = self._day.spent.get(f"{name}{_PICKS}", 0)
        return {"picks_cap_usd": cap / 1_000_000, "picks_spent_today_usd": round(spent / 1_000_000, 6)}

    def _count(self, name: str) -> None:
        counter = getattr(self._metrics, "llm_quota_events_total", None)
        if counter is None:
            return
        try:
            counter.labels(provider=name.removesuffix(_PICKS), reason="daily_budget").inc()
        except Exception:  # pragma: no cover - a metric never fails a routing decision
            pass
