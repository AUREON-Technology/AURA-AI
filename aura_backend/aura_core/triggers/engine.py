"""The trigger dispatch loop.

Mirrors :class:`~aura_core.adapters.runtime.InMemoryEventBus`'s own rule: one broken reaction
must never break another. A trigger's ``action`` runs inside a try/except, so every matching
spec still runs, and the failures are raised together after the last of them. The outbox drain
(``run_outbox_drain``) deletes an entry whose dispatch returns, so swallowing a failure here
would delete an event whose reaction never happened. On the live bus the raise is caught and
counted by the bus itself, so it never reaches the publisher.

Delivery is therefore at-least-once: a retry runs every matching action again, including the
ones that succeeded, so an action must be idempotent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from ..domain.errors import ExecutionError
from ..domain.events import DomainEvent
from ..observability.logging import get_logger
from ..ports.storage import InsightSink

__all__ = ["TriggerSpec", "TriggerEngine", "TriggerContext"]

logger = get_logger("triggers")


@dataclass(frozen=True, slots=True)
class TriggerContext:
    """What a trigger's action is allowed to do. Currently one capability -- surfacing a
    proactive insight -- because that is the one durable reaction this phase actually needs;
    widening this is a deliberate future decision, not a default to grow into."""

    insight_sink: InsightSink
    #: Where a drained ``ToolCallsRecorded`` replays its audit rows, and the *live* bus (the one
    #: under the durable wrapper) where it replays its ``ToolInvoked`` events. ``None`` for a
    #: context that does not serve that event: the action then fails, so the entry is retried
    #: rather than deleted with its records unwritten.
    audit: Any = None
    live_events: Any = None


@dataclass(frozen=True, slots=True)
class TriggerSpec:
    name: str
    event_types: tuple[type[DomainEvent], ...]
    predicate: Callable[[DomainEvent], bool]
    action: Callable[[DomainEvent, TriggerContext], Awaitable[None]]


class TriggerEngine:
    def __init__(self, specs: tuple[TriggerSpec, ...]) -> None:
        self._specs = specs

    async def handle(self, event: DomainEvent, *, context: TriggerContext) -> list[str]:
        fired: list[str] = []
        failures: list[tuple[str, Exception]] = []
        for spec in self._specs:
            if not isinstance(event, spec.event_types):
                continue
            try:
                if not spec.predicate(event):
                    continue
            except Exception:
                logger.warning("trigger predicate failed", extra={"trigger": spec.name})
                continue
            try:
                await spec.action(event, context)
                fired.append(spec.name)
            except Exception as exc:
                logger.warning(
                    "trigger action failed",
                    extra={"trigger": spec.name, "error": type(exc).__name__},
                )
                failures.append((spec.name, exc))
        if failures:
            raise ExecutionError(
                "trigger action failed: "
                + "; ".join(f"{name}: {type(exc).__name__}: {exc}" for name, exc in failures),
                details={"triggers": [name for name, _ in failures]},
                cause=failures[0][1],
                retryable=True,
            )
        return fired

    def __len__(self) -> int:
        return len(self._specs)
