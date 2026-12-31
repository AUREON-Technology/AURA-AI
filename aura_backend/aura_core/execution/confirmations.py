"""Bind a tool-call confirmation to the exact call the user approved (ADR-006; F-04, CB-04).

A side-effecting call that policy holds for confirmation used to be approved by tool name or by a
positional call id (``step_s1``), and the approving request then *re-planned the turn from
scratch*. Nothing tied the approval to what the user had been shown: a re-plan -- a 3B model is
not deterministic, and a poisoned document can steer it -- could produce ``delete_task(B)`` where
the user approved ``delete_task(A)``, and ``B`` ran under ``A``'s approval. Auto-allowed steps
before the gated one ran a second time on resume, too.

The confirmation is stateful now, and lives on the server:

* When a turn stops on confirm-gated calls, :class:`PendingConfirmationStore` saves the turn --
  the plan exactly as executed so far (succeeded steps and their results included), whether the
  tool context was tainted, the owner, session, persona and message -- and issues one opaque,
  unguessable ``approval_id`` per held call. Each held call is recorded with a digest of
  ``(binding, tool, resolved arguments)``, where the binding is the stored turn's own random
  token, so a digest is only ever meaningful for that one pending turn.
* Approving sends those ids back. :meth:`PendingConfirmationStore.claim` checks owner and
  session, consumes the whole pending turn atomically (``Cache.incr``: two concurrent resumes
  cannot both win), and returns a :class:`ResumedTurn` -- the stored plan with the held steps put
  back to ``PENDING``, and a :class:`ConfirmationGrant` for the approved calls only.
* The kernel executes **that stored plan**; it does not re-plan. Steps that already succeeded do
  not run again. The executor asks the grant before each dispatch, and the grant confirms a call
  only if its call id, tool and digest of the *resolved* arguments all match what was approved --
  and only once. Anything else is held for confirmation again, with a fresh approval id.

Fails closed throughout: a cache that is down, an evicted record, a mismatched owner or session,
or a reused id is a refused confirmation (:class:`ConfirmationInvalidError`), never a silent
execution.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Sequence

from ..domain.approvals import ApprovalStatus, ToolApproval
from ..domain.errors import ConfirmationInvalidError
from ..domain.folder_commit import edited_call
from ..domain.identifiers import PlanId, StepId, UserId
from ..domain.planning import (
    Goal,
    Plan,
    PlanRevision,
    PlanStep,
    Priority,
    StepKind,
    StepStatus,
)
from ..observability.logging import get_logger

__all__ = [
    "ConfirmationGrant",
    "HeldTurn",
    "PendingCall",
    "PendingConfirmationStore",
    "ResumedTurn",
    "call_digest",
]

logger = get_logger("confirmations")

#: The ``blocked`` reason the execution engine gives a confirm-gated step.
NEEDS_CONFIRMATION = "needs_confirmation"

_RECORD_KEY = "tool-confirm:pending:v1:{token}"
_CLAIM_KEY = "tool-confirm:claimed:v1:{token}"
_ID_PREFIX = "apr"
_DEFAULT_TTL_S = 3600
#: The longest any hold can wait (``AGENT_TASKS_APPROVAL_TTL_S``'s ceiling). A record stored
#: before holds carried their own TTL gets a claim key this long, so it can never outlive one.
_MAX_HOLD_TTL_S = 7 * 86_400


def call_digest(tool: str, arguments: Mapping[str, Any], *, binding: str) -> str:
    """A stable digest of one call: tool name and canonicalized arguments, bound to one turn.

    Canonical JSON (sorted keys, no whitespace) so the same arguments always hash the same, in
    any key order. ``binding`` is the pending turn's random token, so a digest from one pending
    turn never matches a call in another.
    """
    payload = json.dumps(
        {"binding": binding, "tool": tool, "arguments": dict(arguments)},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PendingCall:
    """A confirm-gated call exactly as the executor was about to dispatch it.

    ``arguments`` are the *resolved* arguments (``${step.output}`` references substituted), which
    are what the user is shown and what a later dispatch is compared against.
    """

    step_id: str
    call_id: str
    tool: str
    arguments: Mapping[str, Any]


class ConfirmationGrant:
    """The calls a user approved, each usable once, and only by the identical call.

    Mutable on purpose: :meth:`admits` consumes the entry it matches -- and the entry it fails
    to match -- so an approval can never confirm a second dispatch, whether that is a retry, a
    replanned step that happens to reuse the call id, or a different call altogether.
    """

    __slots__ = ("_approved", "_binding", "refused", "_plan_steps")

    def __init__(self, approved: Mapping[str, tuple[str, str]], *, binding: str,
                 plan_steps: Mapping[str, str] | None = None) -> None:
        #: call id -> (tool, digest)
        self._approved = dict(approved)
        self._binding = binding
        #: ADR-085 "approve the plan": call id -> tool of the approved plan steps whose arguments were not
        #: known when the person approved (``${s1.output}``). Their digest cannot match, so ``admits``
        #: refuses them as before; :meth:`plan_permits` lets the kernel run them as part of the plan the
        #: person approved -- once each, by the same tool -- still subject to every always-asks check.
        self._plan_steps = dict(plan_steps or {})
        #: Call ids whose approval was presented with a *different* call; for audit and tests.
        self.refused: list[str] = []

    def admits(self, call_id: str, tool: str, arguments: Mapping[str, Any]) -> bool:
        entry = self._approved.pop(call_id, None)
        if entry is None:
            return False
        if entry != (tool, call_digest(tool, arguments, binding=self._binding)):
            self.refused.append(call_id)
            logger.warning(
                "confirmation refused: the call differs from the one approved",
                extra={"call_id": call_id, "tool": tool, "approved_tool": entry[0]},
            )
            return False
        return True

    def plan_permits(self, call_id: str, tool: str) -> bool:
        """Whether this call is an approved plan step whose arguments were filled in later. One-shot."""
        if self._plan_steps.get(call_id) != tool:
            return False
        del self._plan_steps[call_id]
        return True

    @property
    def remaining(self) -> tuple[str, ...]:
        return tuple(self._approved)


@dataclass(frozen=True, slots=True)
class ResumedTurn:
    """A pending turn the caller just approved, ready to execute -- not to re-plan."""

    message: str
    agent: str
    plan: Plan
    tainted: bool
    grant: ConfirmationGrant
    approved_call_ids: tuple[str, ...]
    origin_turn_id: str | None = None
    #: The Desktop IDE workspace root the held turn was proposed in (FSA-006). Pinned on resume so
    #: an approved command runs where the user saw it proposed, not in whatever workspace the
    #: client has open by the time it sends the approval.
    workspace_root: str | None = None
    #: The paired computer the held turn was proposed for (audit D1), pinned the same way: an
    #: approved command runs on that computer, not on whichever one connected since.
    host_device_id: str | None = None
    #: The custom agent the turn was held under (AG-022). It only ever narrows its base persona, so
    #: the resume re-applies it rather than trust the resuming request to name it again.
    custom_agent_id: str | None = None
    #: Where the held turn came from (WP8): ``"remote"`` when it was started from the phone, the
    #: web, or a phone message the IDE relayed. Re-applied on resume, so approving a phone-started
    #: call at the desk still runs it under the phone's rules (the daemon's switches and approvals).
    origin: str | None = None
    #: Where the held turn worked (``TurnRequest.place``), pinned like the workspace root: an approved
    #: command runs in the place it was proposed for.
    place: str | None = None
    #: What the task had cost when it was held (ADR-090), so an OK does not start its limit again.
    spent_usd: float = 0.0
    #: That agent as the kernel reloaded it, owner-scoped, just before the claim; ``None`` for a
    #: built-in persona. Set by the kernel, never read from the stored record.
    custom_agent: Any = None
    #: ADR-085: approval id -> call id, so "allow for this chat" can find the exact call the person saw.
    approved_by_id: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HeldTurn:
    """A pending turn as stored, read without consuming it (:meth:`PendingConfirmationStore.peek`)."""

    message: str
    agent: str
    plan: Plan
    tainted: bool
    origin_turn_id: str | None = None
    workspace_root: str | None = None
    host_device_id: str | None = None
    custom_agent_id: str | None = None
    origin: str | None = None
    place: str | None = None
    spent_usd: float = 0.0


class PendingConfirmationStore:
    """Server-side pending confirmations over the ``Cache`` port (Redis in production).

    Not an adapter: only logic over an injected port, so it sits beside the engine that uses it.
    """

    def __init__(
        self, cache: Any, *, ttl_s: int = _DEFAULT_TTL_S, ledger: Any = None, clock: Any = None,
        inbox: Any = None, session_resolver: Any = None,
    ) -> None:
        self._cache = cache
        self._ttl_s = max(1, int(ttl_s))
        #: Optional durable record of each held call (``domain/approvals.py``). It is history, not
        #: part of the guarantee: the cache record decides whether a call can run, and a ledger that
        #: is down never stops a hold, an approval or a rejection (see ``_ledger_write``).
        self._ledger = ledger
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        #: Optional in-app ``Inbox`` (``notifications/inbox.py``): tells the person a call is waiting.
        #: Like the ledger it is a courtesy -- ``notify`` never raises.
        self._inbox = inbox
        #: ``async (user_id, session_id) -> (session_kind, link_id)``, the push notifier's own: which page
        #: shows the held call, so an inbox row opens the same place as the alert.
        self._resolve_session = session_resolver

    # -- issue ---------------------------------------------------------------------------

    async def issue(
        self,
        *,
        user_id: str,
        session_id: str | None,
        agent: str,
        message: str,
        plan: Plan,
        tainted: bool,
        calls: Sequence[PendingCall],
        turn_id: str | None = None,
        workspace_root: str | None = None,
        ttl_s: int | None = None,
        host_device_id: str | None = None,
        custom_agent_id: str | None = None,
        origin: str | None = None,
        task_id: str | None = None,
        place: str | None = None,
        spent_usd: float = 0.0,
    ) -> dict[str, str]:
        """Store the pending turn; return ``{call_id: approval_id}`` for each held call.

        ``ttl_s`` overrides how long this hold waits: a background task's held push or pull
        request waits a day (``AGENT_TASKS_APPROVAL_TTL_S``, ADR-065), not a chat turn's hour.
        ``task_id`` is that task, told to the inbox only: the task's page is where it is approved."""
        hold_ttl_s = max(1, int(ttl_s)) if ttl_s else self._ttl_s
        if not calls:
            return {}
        token = secrets.token_urlsafe(18)
        entries: list[dict[str, Any]] = []
        approval_ids: dict[str, str] = {}
        for call in calls:
            if call.call_id in approval_ids:
                continue
            nonce = secrets.token_urlsafe(9)
            approval_ids[call.call_id] = f"{_ID_PREFIX}.{token}.{nonce}"
            entries.append({
                "nonce": nonce,
                "step_id": call.step_id,
                "call_id": call.call_id,
                "tool": call.tool,
                "digest": call_digest(call.tool, call.arguments, binding=token),
            })
        record = {
            "v": 1,
            "user_id": user_id,
            "session_id": session_id,
            "agent": agent,
            "message": message,
            "tainted": bool(tainted),
            "turn_id": turn_id,
            "workspace_root": workspace_root,
            "host_device_id": host_device_id,
            "custom_agent_id": custom_agent_id,
            "origin": origin,
            "place": place,
            "spent_usd": spent_usd,
            # How long this record lives, so its claim key can be made to outlive it (ENG-B09).
            "ttl_s": hold_ttl_s,
            "plan": _plan_to_dict(plan),
            "calls": entries,
        }
        await self._cache.set(
            _RECORD_KEY.format(token=token),
            json.dumps(record, ensure_ascii=False, default=str).encode("utf-8"),
            ttl_s=hold_ttl_s,
        )
        if self._ledger is not None:
            created = self._clock()
            held = [
                ToolApproval(
                    id=approval_ids[e["call_id"]], owner_id=UserId(user_id), tool=e["tool"],
                    call_id=e["call_id"], digest=e["digest"], session_id=session_id, turn_id=turn_id,
                    created_at=created, expires_at=created + timedelta(seconds=hold_ttl_s),
                )
                for e in entries
            ]
            await self._ledger_write("record", self._ledger.record_held(held))
        if self._inbox is not None:
            # The tool names and the conversation, never the approval ids: those release the call
            # and live behind ``GET /approvals``.
            try:
                await self._inbox.notify(
                    user_id, "approval_pending",
                    {"tools": sorted({e["tool"] for e in entries})[:10], "count": len(entries), "session_id": session_id,
                     **({"task_id": task_id} if task_id else {}), **await self._where(user_id, session_id)},
                    dedupe_key=f"approval:{token}",
                )
            except Exception:  # noqa: BLE001 -- a hold must never depend on a courtesy
                logger.debug("could not notify about a held call", exc_info=True)
        return approval_ids

    async def _where(self, user_id: str, session_id: str | None) -> dict[str, str]:
        """``session_kind`` and ``link_id`` for the inbox row; nothing when it cannot be told."""
        if self._resolve_session is None or not session_id:
            return {}
        try:
            kind, link_id = await self._resolve_session(user_id, session_id)
        except Exception:  # noqa: BLE001 -- the row is still worth storing without them
            logger.debug("could not tell the held call's session kind", exc_info=True)
            return {}
        return {"session_kind": kind, **({"link_id": link_id} if link_id else {})}

    # -- claim ---------------------------------------------------------------------------

    async def _check(
        self, token: str, nonces: Sequence[str], *, user_id: str, session_id: str | None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Every read-only check on a held turn: present, owned, same conversation, and the named
        calls still pending. Consumes nothing. Fails closed."""
        record_key = _RECORD_KEY.format(token=token)
        try:
            raw = await self._cache.get(record_key)
        except Exception as exc:  # pragma: no cover - defensive: the port swallows its errors
            raise ConfirmationInvalidError("the confirmation could not be verified") from exc
        if raw is None:
            raise ConfirmationInvalidError(
                "this confirmation has expired or was already used; ask again"
            )
        try:
            record = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise ConfirmationInvalidError("the confirmation could not be verified") from exc
        # Ownership before the claim: a token leaked to someone else must not let them burn it.
        if record.get("user_id") != user_id:
            raise ConfirmationInvalidError(
                "this confirmation has expired or was already used; ask again"
            )
        if record.get("session_id") != session_id:
            raise ConfirmationInvalidError(
                "this confirmation belongs to a different conversation",
                details={"reason": "session_mismatch"},
            )
        by_nonce = {c["nonce"]: c for c in record.get("calls") or ()}
        unknown = [n for n in nonces if n not in by_nonce]
        if unknown:
            raise ConfirmationInvalidError("the confirmation names a call that was not pending")
        return record, by_nonce

    async def _load(
        self, approval_ids: Sequence[str], *, user_id: str, session_id: str | None
    ) -> tuple[str, tuple[str, ...], dict[str, Any], dict[str, Any]]:
        """The stored record these ids name, after every ownership check; nothing is consumed."""
        token, nonces = _parse(approval_ids)
        record, by_nonce = await self._check(token, nonces, user_id=user_id, session_id=session_id)
        return token, nonces, record, by_nonce

    async def peek(
        self, approval_ids: Sequence[str], *, user_id: str, session_id: str | None
    ) -> "HeldTurn":
        """Read the pending turn these ids name **without consuming it** (ADR-047, row 51).

        The same owner and session checks as :meth:`claim`, so a stranger learns nothing and gets
        the same refusal. What it returns is the plan as stored; nothing about it can be executed
        from here -- only :meth:`claim` consumes the turn and yields a grant.
        """
        _token, _nonces, record, _by = await self._load(
            approval_ids, user_id=user_id, session_id=session_id
        )
        return HeldTurn(
            message=str(record.get("message") or ""),
            agent=str(record.get("agent") or "orchestrator"),
            plan=_plan_from_dict(record["plan"]),
            tainted=bool(record.get("tainted")),
            origin_turn_id=record.get("turn_id"),
            workspace_root=record.get("workspace_root") or None,
            host_device_id=record.get("host_device_id") or None,
            custom_agent_id=record.get("custom_agent_id") or None,
            origin=record.get("origin") or None,
            place=record.get("place") or None,
            spent_usd=float(record.get("spent_usd") or 0.0),
        )

    async def describe(
        self, approval_ids: Sequence[str], *, user_id: str, session_id: str | None,
        summarize: Callable[[str, Mapping[str, Any]], Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        """What each named held call would do, for a device that never received the turn (AP-03).

        Read-only, with :meth:`peek`'s owner and session checks. Returns one entry per id --
        ``{approval_id, tool, **summarize(tool, arguments)}`` -- ``summarize`` is the caller's
        one-line description (``tools.confirmation_summary.describe_pending_call``, passed in so this
        engine does not depend on ``tools``), never the raw arguments. Nothing is consumed or
        executable from here.
        """
        token, nonces, record, by_nonce = await self._load(
            approval_ids, user_id=user_id, session_id=session_id
        )
        steps = {s.id.value: s for s in _plan_from_dict(record["plan"]).steps}
        out: list[dict[str, Any]] = []
        for nonce in nonces:
            entry = by_nonce[nonce]
            step = steps.get(str(entry.get("step_id")))
            out.append({
                "approval_id": f"{_ID_PREFIX}.{token}.{nonce}",
                "tool": entry["tool"],
                **summarize(entry["tool"], dict(step.arguments) if step else {}),
            })
        return out

    async def _edited(
        self, approval_ids: Sequence[str], edits: Sequence[Mapping[str, Any]], *, user_id: str, session_id: str | None,
    ) -> None:
        """Raise unless every edit is one its call allows, to a call that is being approved."""
        token, nonces, record, _ = await self._load(approval_ids, user_id=user_id, session_id=session_id)
        approving = {f"{_ID_PREFIX}.{token}.{n}" for n in nonces}
        if any(edit.get("approval_id") not in approving for edit in edits):
            raise ConfirmationInvalidError("a change was sent for an action that is not being approved")
        _edited_calls(token, record, edits)

    async def claim(
        self,
        approval_ids: Sequence[str],
        *,
        user_id: str,
        session_id: str | None,
        edits: Sequence[Mapping[str, Any]] = (),
    ) -> ResumedTurn:
        """Consume the pending turn these ids belong to. One-shot; raises if anything is off.

        ``edits`` are what the person changed on the card. They are checked before anything is spent, and
        the approval then covers the call as they left it."""
        token, nonces = _parse(approval_ids)
        if edits:
            await self._edited(approval_ids, edits, user_id=user_id, session_id=session_id)
        record = await self._take(token, nonces, user_id=user_id, session_id=session_id)
        by_nonce = {c["nonce"]: c for c in record.get("calls") or ()}
        approved = {
            by_nonce[n]["call_id"]: (by_nonce[n]["tool"], by_nonce[n]["digest"]) for n in nonces
        }
        # The record: the approved calls are released; the rest of the turn's held calls are
        # held again below under fresh ids, so these ids are spent (superseded).
        await self._record_decisions(
            token, record, user_id, approved=set(nonces), via="chat",
        )
        plan = _plan_from_dict(record["plan"])
        for step_id, call in _edited_calls(token, record, edits).items():
            entry = next(c for c in by_nonce.values() if str(c.get("step_id")) == step_id)
            approved[entry["call_id"]] = (entry["tool"], call_digest(entry["tool"], call, binding=token))
            plan = plan.with_steps([replace(s, arguments=call) for s in plan.steps if s.id.value == step_id])
        templated = {f"step_{s.id.value}" for s in plan.steps if "${" in json.dumps(dict(s.arguments), default=str)}
        plan_steps = {cid: tool for cid, (tool, _digest) in approved.items() if cid in templated}
        # Every held step goes back to PENDING: the approved ones run (if, and only if, the
        # grant matches), the rest are held again and get a fresh approval id.
        plan = plan.with_steps(
            replace(s, status=StepStatus.PENDING, error_kind=None, finished_at=None)
            for s in plan.steps
            if s.status is StepStatus.BLOCKED and s.error_kind == NEEDS_CONFIRMATION
        )
        return ResumedTurn(
            message=str(record.get("message") or ""),
            agent=str(record.get("agent") or "orchestrator"),
            plan=plan,
            tainted=bool(record.get("tainted")),
            grant=ConfirmationGrant(approved, binding=token, plan_steps=plan_steps),
            approved_call_ids=tuple(approved),
            approved_by_id={f"{_ID_PREFIX}.{token}.{n}": by_nonce[n]["call_id"] for n in nonces},
            origin_turn_id=record.get("turn_id"),
            workspace_root=record.get("workspace_root") or None,
            host_device_id=record.get("host_device_id") or None,
            custom_agent_id=record.get("custom_agent_id") or None,
            origin=record.get("origin") or None,
            place=record.get("place") or None,
            spent_usd=float(record.get("spent_usd") or 0.0),
        )

    # -- reject --------------------------------------------------------------------------

    async def reject(
        self, approval_id: str, *, user_id: str, session_id: str | None,
    ) -> None:
        """Refuse a held call: discard the whole pending turn so none of its calls can be approved.

        A held turn is one record with one claim, so rejecting any of its calls ends the turn's
        pending state: every call it still holds is recorded as rejected. Same checks as an
        approval (owner, conversation, one-shot), and the same refusal when it is gone.
        """
        token, nonces = _parse([approval_id])
        record = await self._take(token, nonces, user_id=user_id, session_id=session_id)
        await self._record_decisions(token, record, user_id, approved=set(), via="reject")

    # -- shared --------------------------------------------------------------------------

    async def _take(
        self, token: str, nonces: Sequence[str], *, user_id: str, session_id: str | None,
    ) -> dict[str, Any]:
        """Validate and consume one pending turn's record; return it. Fails closed."""
        record, _by_nonce = await self._check(
            token, nonces, user_id=user_id, session_id=session_id
        )
        record_key = _RECORD_KEY.format(token=token)
        # The claim key is what keeps the turn spent if the delete below fails, so it must live
        # at least as long as the record (ENG-B09): a background hold waits a day or more, and a
        # claim key that ended after the default hour let the same approval be claimed again.
        try:
            record_ttl_s = int(record.get("ttl_s") or _MAX_HOLD_TTL_S)
        except (TypeError, ValueError):
            record_ttl_s = _MAX_HOLD_TTL_S
        try:
            claimed = await self._cache.incr(
                _CLAIM_KEY.format(token=token), ttl_s=max(self._ttl_s, record_ttl_s)
            )
        except Exception as exc:
            raise ConfirmationInvalidError("the confirmation could not be verified") from exc
        if claimed != 1:
            raise ConfirmationInvalidError(
                "this confirmation has expired or was already used; ask again"
            )
        try:
            await self._cache.delete(record_key)
        except Exception:  # pragma: no cover - the claim key already makes it single-use
            logger.debug("could not delete a claimed confirmation record", exc_info=True)
        return record

    async def _record_decisions(
        self, token: str, record: Mapping[str, Any], user_id: str, *, approved: set[str], via: str,
    ) -> None:
        """Write the outcome of a consumed turn to the ledger: ``approved`` nonces were released;
        every other call of the turn is superseded after an approval or rejected after a
        rejection."""
        if self._ledger is None:
            return
        owner = UserId(user_id)
        at = self._clock()
        ids = {c["nonce"]: f"{_ID_PREFIX}.{token}.{c['nonce']}" for c in record.get("calls") or ()}
        released = [ids[n] for n in approved if n in ids]
        rest = [i for n, i in ids.items() if n not in approved]
        if released:
            await self._ledger_write(
                "approve", self._ledger.decide(owner, released, ApprovalStatus.APPROVED, at=at, via=via)
            )
        if rest:
            leftover = ApprovalStatus.REJECTED if via == "reject" else ApprovalStatus.SUPERSEDED
            await self._ledger_write(
                "decide", self._ledger.decide(owner, rest, leftover, at=at, via=via)
            )

    @staticmethod
    async def _ledger_write(what: str, awaitable: Any) -> None:
        try:
            await awaitable
        except Exception:  # noqa: BLE001 -- history must never stop a hold, an approval or a refusal
            logger.warning("approval ledger write failed (%s)", what, exc_info=True)


def _edited_calls(
    token: str, record: Mapping[str, Any], edits: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Step id -> the held call as the person left it on its card."""
    if not edits:
        return {}
    held = {f"{_ID_PREFIX}.{token}.{c['nonce']}": c for c in record.get("calls") or ()}
    steps = {s.id.value: s for s in _plan_from_dict(record["plan"]).steps}
    calls: dict[str, dict[str, Any]] = {}
    for edit in edits:
        entry = held.get(str(edit.get("approval_id")))
        step = steps.get(str(entry.get("step_id"))) if entry else None
        if step is None:
            raise ConfirmationInvalidError("a change was sent for an action that is not being approved")
        try:
            calls[step.id.value] = edited_call(entry["tool"], calls.get(step.id.value) or step.arguments, edit)
        except ValueError as exc:
            raise ConfirmationInvalidError(str(exc), details={"reason": "edit_refused"}) from exc
    return calls


def _parse(approval_ids: Sequence[str]) -> tuple[str, tuple[str, ...]]:
    ids = [i for i in dict.fromkeys(approval_ids) if isinstance(i, str)]
    if not ids:
        raise ConfirmationInvalidError("no confirmation was given")
    tokens: set[str] = set()
    nonces: list[str] = []
    for approval_id in ids:
        parts = approval_id.split(".")
        if len(parts) != 3 or parts[0] != _ID_PREFIX or not parts[1] or not parts[2]:
            raise ConfirmationInvalidError("the confirmation id is not one this server issued")
        tokens.add(parts[1])
        nonces.append(parts[2])
    if len(tokens) != 1:
        raise ConfirmationInvalidError(
            "one confirmation can only approve calls from a single turn",
            details={"reason": "mixed_turns"},
        )
    return tokens.pop(), tuple(nonces)


# -- plan (de)serialization -------------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _dt(value: Any) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) and value else None


def _plan_to_dict(plan: Plan) -> dict[str, Any]:
    goal = plan.goal
    return {
        "id": plan.id.value,
        "goal": {
            "description": goal.description,
            "success_criteria": list(goal.success_criteria),
            "constraints": list(goal.constraints),
            "priority": int(goal.priority.value),
            "deadline": _iso(goal.deadline),
            "metadata": dict(goal.metadata),
            "conversation": goal.conversation,
            "folder": goal.folder,
        },
        "steps": [
            {
                "id": s.id.value,
                "kind": s.kind.value,
                "description": s.description,
                "depends_on": [d.value for d in s.depends_on],
                "tool": s.tool,
                "arguments": dict(s.arguments),
                "status": s.status.value,
                "priority": int(s.priority.value),
                "attempts": s.attempts,
                "max_attempts": s.max_attempts,
                "result": s.result,
                "error_kind": s.error_kind,
                "started_at": _iso(s.started_at),
                "finished_at": _iso(s.finished_at),
                "duration_ms": s.duration_ms,
            }
            for s in plan.steps
        ],
        "revisions": [
            {
                "revision": r.revision,
                "reason": r.reason,
                "at": _iso(r.at),
                "added_steps": [s.value for s in r.added_steps],
                "removed_steps": [s.value for s in r.removed_steps],
            }
            for r in plan.revisions
        ],
        "created_at": _iso(plan.created_at),
        "max_steps": plan.max_steps,
        "generation_tokens": plan.generation_tokens,
        "dividing": plan.dividing,
        "alone": plan.alone,
        "ids_used": plan.ids_used,
    }


def _plan_from_dict(data: Mapping[str, Any]) -> Plan:
    goal = data["goal"]
    steps = tuple(
        PlanStep(
            id=StepId(s["id"]),
            kind=StepKind(s["kind"]),
            description=s["description"],
            depends_on=tuple(StepId(d) for d in s.get("depends_on") or ()),
            tool=s.get("tool"),
            arguments=dict(s.get("arguments") or {}),
            status=StepStatus(s["status"]),
            priority=Priority(int(s.get("priority", Priority.NORMAL.value))),
            attempts=int(s.get("attempts", 0)),
            max_attempts=int(s.get("max_attempts", 2)),
            result=s.get("result"),
            error_kind=s.get("error_kind"),
            started_at=_dt(s.get("started_at")),
            finished_at=_dt(s.get("finished_at")),
            duration_ms=float(s.get("duration_ms", 0.0)),
        )
        for s in data.get("steps") or ()
    )
    revisions = tuple(
        PlanRevision(
            revision=int(r["revision"]),
            reason=str(r.get("reason", "")),
            at=_dt(r.get("at")) or datetime.now().astimezone(),
            added_steps=tuple(StepId(s) for s in r.get("added_steps") or ()),
            removed_steps=tuple(StepId(s) for s in r.get("removed_steps") or ()),
        )
        for r in data.get("revisions") or ()
    )
    kwargs: dict[str, Any] = {}
    created = _dt(data.get("created_at"))
    if created is not None:
        kwargs["created_at"] = created
    kwargs["ids_used"] = int(data.get("ids_used") or 0)
    kwargs["alone"] = str(data.get("alone") or "")
    if data.get("dividing"):
        # Only an agent that writes files divides its task (ADR-090), so the one says the other.
        kwargs.update(dividing=True, authoring=True)
    return Plan(
        id=PlanId(data["id"]),
        goal=Goal(
            description=goal["description"],
            success_criteria=tuple(goal.get("success_criteria") or ()),
            constraints=tuple(goal.get("constraints") or ()),
            priority=Priority(int(goal.get("priority", Priority.NORMAL.value))),
            deadline=_dt(goal.get("deadline")),
            metadata=dict(goal.get("metadata") or {}),
            conversation=str(goal.get("conversation") or ""),
            folder=str(goal.get("folder") or ""),
        ),
        steps=steps,
        revisions=revisions,
        max_steps=int(data.get("max_steps", max(24, len(steps)))),
        generation_tokens=int(data.get("generation_tokens", 0)),
        **kwargs,
    )
