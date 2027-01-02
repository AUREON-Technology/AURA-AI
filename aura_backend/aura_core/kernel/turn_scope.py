"""Per-turn memo of lookups whose answer one turn does not need twice (KAN-109).

A turn used to ask the same questions several times: whether the user has a paired desktop
(a Redis round trip through the host-agent relay, once for the tool list and again for the
system prompt), what its workload hint is (re-scoring the message's complexity three times),
and which registry model serves it. Each answer is fixed for the length of a turn, or close
enough that the second asking only adds latency.

The memo is ambient (a ``ContextVar``) rather than threaded through every signature, so the
kernel's stages and the composition root's tool hooks can share it without changing the ports
between them. It is opened once per turn by the kernel and inherited by every task the turn
starts; a delegated sub-turn opens its own. Outside a turn there is no memo and every lookup
runs as it always did.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterator

from ..domain.web_reads import WebReads
from ..llm.turn_embeddings import embedding_memo_scope

__all__ = ["TurnLookups", "current_turn_lookups", "record_generated_file", "take_unshown_generated_files", "turn_lookup_scope"]


@dataclass(slots=True)
class TurnLookups:
    """What this turn has already resolved. Mutable: filled lazily by the first asker."""

    #: ``user_id.value`` -> whether a desktop session resolved for that user this turn.
    desktop: dict[str, bool] = field(default_factory=dict)
    #: ``(request, hint)``: the request object the hint was computed for. Keyed by identity, so a
    #: resumed confirmation (a new request carrying the held turn's persona) is recomputed.
    workload: tuple[Any, Any] | None = None
    #: ``user_id.value`` -> the registry model tag this turn's generations use (or ``None``).
    assigned_model: dict[str, str | None] = field(default_factory=dict)
    #: The private context sources this turn skipped because no provider could take them
    #: (KAN-112); empty when nothing was skipped.
    skipped_private_context: tuple[str, ...] = ()
    #: Whether no provider could take this turn once it became SENSITIVE (KAN-112): set with
    #: the context skip, read by the tool list.
    private_unservable: bool = False
    #: Whether tools whose output would make the turn SENSITIVE were left out of it, for the
    #: same reason. Their output could never be answered from, so offering them only produced an
    #: approval card whose approved calls then failed the turn.
    skipped_private_tools: bool = False
    #: Whose limit that is, once something was skipped: ``"server"`` when no configured model may read
    #: private content, ``"picked"`` when only the model the person picked may not, ``"busy"`` when the ones
    #: that may cannot answer right now.
    private_limit: str = "server"
    #: Whether the message asked for something private (``planning/private_intent.py``). Only then does an
    #: answer written without it say so, except where the whole server is limited.
    private_asked: bool = True
    #: What the person wrote, as the kernel guarded it: this turn's message and the session's
    #: earlier user messages (audit B5). ``remember_fact`` stores only facts these restate. A
    #: delegated sub-turn inherits its parent's: its own "message" is a brief the parent's model
    #: wrote, not something the person said.
    user_statements: tuple[str, ...] = ()
    #: The ``RunBudgetGate`` governing this turn's tool dispatches, and the parent turn's gate
    #: when this turn is a delegated sub-turn (audit T-08). Linking the child gate to the parent
    #: ensures delegation cannot reset the root turn's ``TOOLS_MAX_CALLS_PER_TURN`` cap.
    parent_tool_gate: Any = None
    tool_gate: Any = None
    #: ADR-084: the ``FileRef`` of every file this turn made, in order, for the ``done`` frame and the
    #: steps' frames. A delegated sub-turn appends to its parent's list, so the person sees them all.
    generated_files: list[dict[str, Any]] = field(default_factory=list)
    #: How many of ``generated_files`` have already been put on a step frame.
    generated_files_shown: int = 0
    #: What this turn found and opened on the web. A delegated sub-turn shares the pages.
    web_reads: WebReads = field(default_factory=WebReads)
    #: ADR-089: this coding turn's workbench, the records of the session's finished work, and the steps
    #: this turn ran, for the record it leaves. A delegated sub-turn has its own.
    workbench: Any = None
    work_records: tuple[Any, ...] = ()
    finished_steps: tuple[Any, ...] = ()
    #: ADR-090: the ``PartRunner`` of a turn that divided its task, for the ``done`` frame.
    parts: Any = None
    #: ADR-090: what this task had cost before the person's OK resumed it, in dollars.
    spent_before_usd: float = 0.0


def record_generated_file(ref: dict[str, Any]) -> None:
    """Note a file the running turn made (no-op outside a turn)."""
    lookups = _CURRENT.get()
    if lookups is not None:
        lookups.generated_files.append(dict(ref))


def take_unshown_generated_files() -> list[dict[str, Any]]:
    """The files made since the last step frame took them, for that step's frame."""
    lookups = _CURRENT.get()
    if lookups is None:
        return []
    fresh = lookups.generated_files[lookups.generated_files_shown:]
    lookups.generated_files_shown = len(lookups.generated_files)
    return list(fresh)


_CURRENT: ContextVar[TurnLookups | None] = ContextVar("aura_turn_lookups", default=None)


def current_turn_lookups() -> TurnLookups | None:
    """The running turn's memo, or ``None`` outside a turn."""
    return _CURRENT.get()


@contextlib.contextmanager
def turn_lookup_scope() -> Iterator[TurnLookups]:
    """Open a fresh memo for everything awaited inside the block.

    Also the turn's query-embedding memo (KAN-111): memory recall, retrieval and the semantic
    cache then embed the message once between them.
    """
    parent = _CURRENT.get()
    lookups = TurnLookups(
        user_statements=parent.user_statements if parent is not None else (),
        parent_tool_gate=(
            (parent.tool_gate or parent.parent_tool_gate) if parent is not None else None
        ),
    )
    if parent is not None:
        # One list for the whole turn: a delegated helper's file is still this turn's file.
        lookups.generated_files = parent.generated_files
        lookups.web_reads = parent.web_reads.for_helper()
    token = _CURRENT.set(lookups)
    try:
        with embedding_memo_scope():
            yield lookups
    finally:
        try:
            _CURRENT.reset(token)
        except ValueError:  # pragma: no cover - a stream finalised in a foreign context
            _CURRENT.set(parent)
