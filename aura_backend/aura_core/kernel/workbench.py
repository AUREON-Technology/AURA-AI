"""The kernel's side of a coding turn's workbench (ADR-089): how large its prompts may be, what the
session left on it, the answer's prompt, and what the turn leaves behind.

Off unless ``AURA_LLM_CODING_MAX_PROMPT_TOKENS`` is set; only the short records of finished work are kept
either way. See :mod:`aura_core.domain.workbench` for the workbench itself.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Mapping, Sequence

from ..context.engine import AssembledContext, ContextRequest
from ..domain.engineer_output import COMMAND_TOOLS, run_detail
from ..domain.messages import Conversation
from ..domain.planning import StepKind, StepStatus
from ..domain.workbench import Workbench
from ..memory.work_log import WorkRecord, render_records
from ..observability.logging import get_logger
from ..safety.guards import redact_secrets
from .turn_scope import current_turn_lookups

__all__ = ["WorkbenchMixin", "work_record"]

logger = get_logger("kernel.workbench")

#: What a coding turn may ask a model to write: a plan that quotes the code it edits, and an answer that
#: explains the change. Each provider's own output limit still applies.
_PLAN_TOKENS = 8_000
_ANSWER_TOKENS = 8_192
#: Room kept beside the prompt for the longest thing a coding turn asks for, thinking included.
_REPLY_ROOM = 24_000
#: Below this a cut-down prompt helps nobody: the provider is left out of the sizing instead.
_SMALLEST_LIMIT = 8_000
#: One call may be sized for at most this part of what is left of a day's cap: the turn makes several.
_ROOM_SHARE = 0.5
#: Finished-work records shown to the planner and the answer, in characters: with a workbench, without.
_RECORD_CHARS = (6_000, 1_500)
#: How much more of the conversation a planner with a workbench reads.
_CONVERSATION_ROOM = 8


def work_record(message: str, steps: Sequence[Any]) -> str:
    """What one finished job was, from its own steps: the request, the files it changed, the commands
    and how they ended, what failed and what was left. Empty for a turn that used no tools."""
    changed: dict[str, None] = {}
    commands: list[str] = []
    failed: list[str] = []
    left = 0
    used = False
    for step in steps:
        if step.kind is StepKind.DELEGATE and step.status is StepStatus.SUCCEEDED:
            changed.update(dict.fromkeys(map(str, step.arguments.get("files") or ())))
        if not step.tool:
            continue
        used = True
        if step.status is StepStatus.FAILED:
            failed.append(f"{step.description[:80]} ({step.error_kind or 'error'})")
        elif step.status is not StepStatus.SUCCEEDED:
            left += 1
        else:
            detail = run_detail(step.tool, step.arguments, step.result or "")
            for block in ({"path": detail["path"]}, *detail["blocks"]):
                if isinstance(block, Mapping) and block.get("path"):
                    changed[str(block["path"])] = None
            if step.tool in COMMAND_TOOLS:
                code = next((b.get("exit_code") for b in detail["blocks"] if b.get("type") == "command"), None)
                ended = "ended" if code is None else "passed" if code == 0 else f"exit code {code}"
                commands.append(f"{str(step.arguments.get('command') or '')[:80]} ({ended})")
    if not used:
        return ""
    parts = [f"Asked: {' '.join(message.split())[:200]}"]
    if changed:
        names = list(changed)
        parts.append("Changed: " + ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else ""))
    if commands:
        parts.append("Ran: " + "; ".join(commands[-4:]))
    if failed:
        parts.append("Failed: " + "; ".join(failed[-3:]))
    if left:
        parts.append(f"Not done: {left} step{'s' if left != 1 else ''}")
    return re.sub(r"\s+", " ", ". ".join(parts))


class WorkbenchMixin:
    """Methods of :class:`~aura_core.kernel.kernel.AIKernel`; uses its ``_deps``."""

    @staticmethod
    def _workbench() -> Workbench | None:
        lookups = current_turn_lookups()
        return lookups.workbench if lookups is not None else None

    def _codes(self, request: Any) -> bool:
        """An agentic persona working in a session (the Engineer), the only kind that has a workbench."""
        agent = self._resolve_agent(request)
        return agent is not None and agent.max_plan_iterations > 1

    def _coding_limits(
        self, request: Any, names: Sequence[str] | None = None,
    ) -> tuple[tuple[str, int], ...]:
        """``(provider, most prompt tokens)`` for a coding turn, in the order they would be tried.

        The setting is the ceiling. Below it each provider's own limits decide: its context window less
        room for a reply, its declared prompt cap, its tokens per minute (a larger request is refused
        whole), half of what is left of its daily cap at the price of a prompt nothing re-uses, and half of
        what is left of today's token allowances, the person's own included. Without the last one a large
        request is refused while small ones still pass, and the turn moves to the backup model early.

        ``names`` sizes for those providers instead of the turn's own: a helper agent's (ADR-090)."""
        settings = getattr(self._deps.settings, "llm", None) if self._deps.settings is not None else None
        ceiling = int(getattr(settings, "coding_max_prompt_tokens", 0) or 0)
        if ceiling <= 0:
            return ()
        router = self._deps.router
        declared = {
            c.name: int(getattr(c, "max_prompt_tokens", 0) or 0)
            for c in (getattr(settings, "providers", ()) or ())
        }
        spend, quota = getattr(router, "spend", None), getattr(router, "quota", None)
        tokens_left = getattr(router, "room_tokens", None)
        found: list[tuple[str, int]] = []
        for name in self._turn_providers(request) if names is None else names:
            provider = router.get(name)
            if provider is None:
                continue
            caps = provider.capabilities
            reply = min(caps.max_output_tokens, _REPLY_ROOM)
            limit = min(ceiling, int(caps.context_window * 0.95) - reply)
            if declared.get(name):
                limit = min(limit, declared[name])
            tpm = quota.limits(name).tpm if quota is not None else 0
            if tpm:
                limit = min(limit, tpm - reply)
            room = spend.room_usd(name, pick=request.pinned_model is not None) if spend is not None else None
            if room is not None and caps.cost_per_1k_input_usd > 0:
                reply_usd = reply * caps.cost_per_1k_output_usd / 1000
                paid = (room * _ROOM_SHARE - reply_usd) / (caps.cost_per_1k_input_usd * 1.25) * 1000
                limit = min(limit, int(paid))
            left = tokens_left(name) if tokens_left is not None else None
            if left is not None:
                limit = min(limit, int(left * _ROOM_SHARE) - min(caps.max_output_tokens, _ANSWER_TOKENS))
            if limit >= min(_SMALLEST_LIMIT, ceiling):
                found.append((name, limit))
        return tuple(found)

    async def _open_workbench(self, request: Any) -> tuple[Any, bool]:
        """Open this turn's workbench with what the session left on it. Returns the request, asking for
        a longer answer when there is one, and whether anything brought back is tainted (KAN-101)."""
        lookups = current_turn_lookups()
        if lookups is None or not self._codes(request):
            return request, False
        work = getattr(self._deps.episodic, "work", None)
        kept = work is not None and request.session_id is not None
        tainted = False
        try:
            if kept:
                records = await work.records(request.session_id, request.user_id)
                lookups.work_records = records
                tainted = any(r.tainted for r in records)
            limits = self._coding_limits(request)
            if not limits or limits[0][1] <= self._max_prompt_tokens(request):
                return request, tainted
            bench = Workbench(
                limits=limits, count=self._deps.router.tokenizer(limits[0][0]).count, plan_tokens=_PLAN_TOKENS
            )
            if kept:
                tainted = await work.open(request.session_id, request.user_id, bench) or tainted
            lookups.workbench = bench
            return replace(
                request, max_output_tokens=max(request.max_output_tokens, _ANSWER_TOKENS)
            ), tainted
        except Exception:
            # Without it the turn works as it always did, on a small prompt.
            logger.warning("the coding workbench could not be opened", exc_info=True)
            return request, True

    def _finished_work(self) -> str:
        lookups = current_turn_lookups()
        records = lookups.work_records if lookups is not None else ()
        return render_records(records, max_chars=_RECORD_CHARS[0 if self._workbench() is not None else 1])

    def _assemble_answer(self, request: Any, context: ContextRequest, outcome: Any) -> AssembledContext:
        """The answer's prompt. With a workbench: its material first, word for word as the planner and
        the file writer were sent it, then everything else in what is left of the room."""
        engine = self._deps.context
        lookups = current_turn_lookups()
        plan = getattr(outcome, "plan", None)
        if lookups is not None and plan is not None and self._codes(request):
            lookups.finished_steps = tuple(plan.steps)
        records = self._finished_work() if self._codes(request) else ""
        finished = (("finished_work", f"Finished earlier in this session:\n{records}"),) if records else ()
        bench = self._workbench()
        if bench is None:
            return engine.assemble(
                replace(context, tool_results=(*finished, *context.tool_results)) if finished else context
            )
        if plan is not None:
            bench.note(plan.steps)
        # What a helper or an unplanned step produced is not on the workbench; it goes where it always did.
        on_bench = {str(s.result) for s in plan.steps if s.result} if plan is not None else set()
        others = tuple(r for r in context.tool_results if r[1] not in on_bench)

        def build(name: str, limit: int) -> AssembledContext:
            prefix, used = bench.prefix(limit)
            caps = self._deps.router.get(name).capabilities
            window = caps.context_window
            built = engine.assemble(replace(
                context, tool_results=(*finished, *others),
                context_window=max(1024, window - used), max_prompt_tokens=max(512, limit - used),
            ))
            snapshot = built.snapshot
            if snapshot is not None:
                total = snapshot["used"] + used
                snapshot = {
                    **snapshot, "used": total, "budget": limit, "window": window,
                    "percent": min(100, round(100 * total / max(limit, 1))),
                    # What this model can really write, not what its window has free.
                    "reply_reserve": min(snapshot["reply_reserve"], caps.max_output_tokens),
                    "parts": {**snapshot["parts"], "tools": snapshot["parts"]["tools"] + used},
                }
            return replace(
                built, conversation=Conversation.of((*prefix, *built.conversation)),
                prompt_tokens=built.prompt_tokens + used, snapshot=snapshot,
            )

        first_name, first_limit = bench.limits[0]
        first = build(first_name, first_limit)
        smaller = {
            name: build(name, limit) for name, limit in bench.limits[1:] if limit < first_limit
        }
        return replace(
            first,
            conversation=replace(
                first.conversation, per_provider={n: b.conversation for n, b in smaller.items()}
            ),
            provider_snapshots={n: b.snapshot for n, b in smaller.items() if b.snapshot is not None},
        )

    async def _keep_work(self, request: Any, *, tainted: bool) -> None:
        """Leave the workbench and a record of this job for the session's next message. Never raises."""
        lookups = current_turn_lookups()
        work = getattr(self._deps.episodic, "work", None)
        if lookups is None or work is None or request.session_id is None:
            return
        try:
            if lookups.finished_steps:
                text = work_record(request.message, lookups.finished_steps)
                if text:
                    await work.record(
                        request.session_id, request.user_id,
                        WorkRecord(redact_secrets(text)[0], tainted=tainted),
                    )
            bench = lookups.workbench
            if bench is not None:
                await work.save(
                    request.session_id, request.user_id, bench, tainted=tainted,
                    clean=lambda text: redact_secrets(text)[0],
                )
        except Exception:
            logger.warning("the session's work could not be kept", exc_info=True)
