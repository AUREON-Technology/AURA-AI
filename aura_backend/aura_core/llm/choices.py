"""Which models a person may pick by name, and why the others are not on offer.

Owner decision 2026-12-24 (``docs/plans/chat-model-picker_plan.md``): people choose any model they
prefer, and a model that costs too much is neither shown nor accepted. The rule is one price line (USD per
million tokens in, and out) that a SuperAdmin sets in the console, plus a list of models hidden by hand.
Both are read here by the router, which refuses, and by ``GET /models``, which lists: one answer, so what
is shown is what works.

A model is on offer when all of these hold:

* it writes answers, and is not AURA's own last-resort backup;
* nobody hid it;
* a third party that charges for it has a price declared (``COST_INPUT``/``COST_OUTPUT``): with no price
  nobody can say it is cheap enough. AURA's own models need none;
* neither price is above the line;
* if its slot is kept to other work (``WORKLOADS``), so that a chat reaches it only because a person asked,
  it has a daily cap. That is the same condition a paid chat backup has (``llm/backups.py``).

The line is stored, so every gateway worker follows the same one, and each re-reads it after
:attr:`ModelChoices.ttl_s`. When the store cannot be read the last line known stays in force; a process
that never read it follows the deployment's own setting.
"""

from __future__ import annotations

import logging
import math
from dataclasses import replace
from typing import Any, Iterable, Mapping

from ..domain.errors import ValidationError
from ..domain.llm import DataClassification, ProviderCapabilities, WorkloadClass
from ..domain.model_choices import (
    DEFAULT_PICKER_MAX_INPUT_USD_PER_M,
    DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M,
    ModelChoicePolicy,
)
from .backups import CHAT_WORKLOADS, ChatBackups
from .spend import DailySpend

__all__ = ["ModelChoices", "usd_per_million"]

logger = logging.getLogger(__name__)

#: The highest price line the console accepts, USD per million tokens.
MAX_LINE_USD_PER_M = 1000.0
_MAX_HIDDEN = 100


def usd_per_million(per_1k: float) -> float:
    """A declared price (USD per 1,000 tokens) as people quote it. Rounded: 0.0033 * 1000 is not 3.3."""
    return round(per_1k * 1000.0, 6)


class ModelChoices:
    def __init__(
        self,
        *,
        max_input_usd_per_m: float = DEFAULT_PICKER_MAX_INPUT_USD_PER_M,
        max_output_usd_per_m: float = DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M,
        store: Any = None,
        audit: Any = None,
        clock: Any = None,
        ttl_s: float = 15.0,
    ) -> None:
        self._defaults = (max_input_usd_per_m, max_output_usd_per_m)
        #: ``get() -> ModelChoicePolicy | None`` / ``put(ModelChoicePolicy)``; ``None``: defaults only.
        self._store = store
        self._audit = audit
        self._clock = clock
        self.ttl_s = ttl_s
        self._set = ModelChoicePolicy()
        self._read_at: float | None = None
        self._caps: dict[str, ProviderCapabilities] = {}
        self._spend = DailySpend()
        self._backups = ChatBackups()

    def bind(
        self,
        capabilities: Mapping[str, ProviderCapabilities],
        *,
        spend: DailySpend,
        backups: ChatBackups,
    ) -> None:
        """Learn the providers' own declarations. Called once, by the router that owns them, after the
        caps and the backups are bound."""
        self._caps = dict(capabilities)
        self._spend = spend
        self._backups = backups

    # -- the rule --------------------------------------------------------------------------

    @property
    def policy(self) -> ModelChoicePolicy:
        """What the console set, as last read."""
        return self._set

    @property
    def line(self) -> tuple[float, float]:
        """The prices in force: the console's, else the deployment's."""
        return (
            self._defaults[0] if self._set.max_input_usd_per_m is None else self._set.max_input_usd_per_m,
            self._defaults[1] if self._set.max_output_usd_per_m is None else self._set.max_output_usd_per_m,
        )

    def refusal(self, name: str) -> str | None:
        """Why nobody may pick ``name``, or ``None`` when it is on offer. For the console: a person is
        only ever told that the model is not on offer."""
        caps = self._caps.get(name)
        if caps is None:
            return "not_configured"
        if not caps.is_generative:
            return "not_a_chat_model"
        if self._backups.is_own(name):
            return "backup_only"
        if name in self._set.hidden:
            return "hidden"
        prices = (caps.cost_per_1k_input_usd, caps.cost_per_1k_output_usd)
        if caps.third_party and min(prices) <= 0:
            return "no_price"
        if any(usd_per_million(p) > limit for p, limit in zip(prices, self.line)):
            return "above_price_line"
        if self.outside_everyday_work(name) and caps.third_party and not self._spend.capped(name):
            return "no_daily_cap"
        if name in self._spend.problems:
            return "price_problem"
        return None

    def outside_everyday_work(self, name: str) -> bool:
        """Whether a chat reaches ``name`` only because a person picked it: its slot is kept to other work."""
        caps = self._caps.get(name)
        return caps is not None and not caps.serves_workload(WorkloadClass.INTERACTIVE)

    @property
    def restricts_data(self) -> bool:
        """Whether a model on offer takes no private chat although its slot's ceiling would allow it."""
        return any(self.outside_everyday_work(n) and c.third_party for n, c in self._caps.items())

    def reads_private_chat(self, name: str) -> bool:
        """Whether a chat that uses the person's documents or memories may go to ``name``."""
        caps = self._caps[name]
        if self.outside_everyday_work(name) and caps.third_party:
            return False
        return caps.max_data_classification is DataClassification.SENSITIVE

    def writes_code(self, name: str) -> bool:
        """Whether a person may pick ``name`` for coding work, which is private from the start."""
        caps = self._caps[name]
        return (
            caps.serves_workload(WorkloadClass.ENGINEER)
            and caps.supports_tools
            and caps.max_data_classification is DataClassification.SENSITIVE
        )

    def chats(self, workload: WorkloadClass, name: str) -> bool:
        """Whether a pick of ``name`` for ``workload`` is a chat its slot does not serve by itself."""
        return workload in CHAT_WORKLOADS and self.outside_everyday_work(name)

    # -- the stored line -------------------------------------------------------------------

    def _now(self) -> float:
        return self._clock.monotonic() if self._clock is not None else 0.0

    async def refresh(self, *, force: bool = False) -> None:
        """Re-read what the console set, at most every :attr:`ttl_s`. Never raises: a store that is down
        must not stop chats, and the last line known is still a line."""
        if self._store is None:
            return
        now = self._now()
        if not force and self._read_at is not None and 0 <= now - self._read_at < self.ttl_s:
            return
        self._read_at = now
        try:
            self._set = await self._store.get() or ModelChoicePolicy()
        except Exception:
            logger.warning("the model price line could not be read; the last one known stays", exc_info=True)

    async def set_policy(self, actor: str, changes: Mapping[str, Any]) -> None:
        """Change the fields named in ``changes`` (``max_input_usd_per_m``, ``max_output_usd_per_m``:
        a price, or ``None`` for the deployment's own; ``hidden``: the whole list). Audited."""
        if self._store is None:
            raise ValidationError("the models on offer are not stored on this deployment")
        wanted: dict[str, Any] = {}
        for field_name in ("max_input_usd_per_m", "max_output_usd_per_m"):
            if field_name in changes:
                wanted[field_name] = _price(field_name, changes[field_name])
        if "hidden" in changes:
            wanted["hidden"] = self._known(changes["hidden"])
        # Read again first, so a change made on another worker is changed, not undone.
        before = await self._store.get() or ModelChoicePolicy()
        after = replace(before, **wanted)
        if after != before:
            now = self._clock.now() if self._clock is not None else None
            after = replace(after, updated_at=now, updated_by=actor)
            await self._store.put(after)
            await self._record(actor, before, after)
        self._set = after
        self._read_at = self._now()

    def _known(self, names: Iterable[Any]) -> frozenset[str]:
        hidden = frozenset(str(n).strip() for n in names)
        # A model hidden earlier and since removed from the settings may stay on the list.
        unknown = sorted(hidden - set(self._caps) - self._set.hidden)
        if unknown or len(hidden) > _MAX_HIDDEN:
            raise ValidationError("hidden names a model this deployment does not have",
                                  details={"field": "hidden", "unknown": unknown[:5]})
        return hidden

    async def _record(self, actor: str, before: ModelChoicePolicy, after: ModelChoicePolicy) -> None:
        if self._audit is None:
            return
        from ..ports.runtime import AuditEvent

        await self._audit.record(AuditEvent(
            action="models.choices", actor=actor, outcome="ok", resource="llm:model-choices",
            detail={
                "max_input_usd_per_m": {"from": before.max_input_usd_per_m, "to": after.max_input_usd_per_m},
                "max_output_usd_per_m": {"from": before.max_output_usd_per_m, "to": after.max_output_usd_per_m},
                "hidden": sorted(after.hidden - before.hidden),
                "shown": sorted(before.hidden - after.hidden),
            },
        ))


def _price(field_name: str, value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or not 0 <= value <= MAX_LINE_USD_PER_M:
        raise ValidationError(
            f"{field_name} must be a price from 0 to {MAX_LINE_USD_PER_M:g} USD per million tokens, or empty",
            details={"field": field_name},
        )
    return round(float(value), 4)
