"""The kernel's side of a coding task divided between agents (ADR-090): whether this turn may divide its
task, and the handler that gives each ``delegate`` step to a helper.

Off unless ``AURA_PARALLEL_AGENTS_*`` is set for the person. See :mod:`aura_core.kernel.parts` for a helper
and :mod:`aura_core.domain.parts` for the rules.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..domain.delivery import is_repo_name
from ..domain.parts import PART_OWN_TOOLS, PART_WRITE_TOOLS, Alone, Difficulty, PartModels
from ..domain.planning import StepKind, StepStatus
from ..domain.workbench import Workbench
from ..llm.router import current_turn_budget
from ..observability.logging import get_logger
from ..prompts.language import reply_language
from .parts import PartRunner, TaskLimit
from .turn_scope import current_turn_lookups
from .workbench import _PLAN_TOKENS

__all__ = ["DividedTurnsMixin", "HELPER_PROMPT_TOKENS"]

logger = get_logger("kernel.divided_turns")

#: The most a helper's prompt may hold. A part is small by design, and the easy ones go to models whose
#: price goes up for a longer prompt.
HELPER_PROMPT_TOKENS = 60_000


class DividedTurnsMixin:
    """Methods of :class:`~aura_core.kernel.kernel.AIKernel`; uses its ``_deps`` and ``active_turns``."""

    def _parallel_settings(self) -> Any:
        return getattr(self._deps.settings, "parallel_agents", None)

    def _part_models(self) -> PartModels:
        """The operator's table, with only the models this deployment has."""
        settings = self._parallel_settings()
        if settings is None:
            return PartModels()
        table = PartModels({
            Difficulty.SIMPLE: settings.simple, Difficulty.READING: settings.reading,
            Difficulty.MEDIUM: settings.medium, Difficulty.HARD: settings.hard,
        })
        return table.known(n for n in settings.provider_names if self._deps.router.get(n) is not None)

    def _warn_of_unknown_part_models(self) -> None:
        """Said once at start: a misspelt name would otherwise only show as work given to another model."""
        settings = self._parallel_settings()
        if settings is None or not settings.configured:
            return
        # By name, not from the list of ordinary providers: a model that otherwise waits to be picked counts.
        missing = [n for n in settings.provider_names if self._deps.router.get(n) is None]
        if missing:
            logger.warning(
                "AURA_PARALLEL_AGENTS_* names models that are not configured here; they are left out",
                extra={"providers": missing},
            )

    async def _may_divide(self, request: Any, tools: Sequence[Mapping[str, Any]]) -> bool:
        """Whether this turn's planner may give parts to other agents.

        Only in a coding session for now (owner's choice: chats once a live test went well), only the
        Engineer's own turn in a workspace it can write to, with someone there to ask when the
        task reaches its limit. Not when the person picked the model themselves, and not on their own
        computer yet: there every write asks them, and three agents asking at once is no help."""
        if not PART_WRITE_TOOLS & {str(t.get("name")) for t in tools}:
            return False
        return any(self._part_models().by_difficulty.values()) and await self._leads(request)

    async def _leads(self, request: Any) -> bool:
        """Whether this turn's agent is one that may lead others: also whose task has a limit, since the
        person should be asked at the same point whether it took helpers or did all of it alone."""
        settings, deps = self._parallel_settings(), self._deps
        if settings is None or not settings.on_for(request.user_id.value):
            return False
        if (
            not request.code_session or request.delegation_depth > 0 or request.unattended or request.pinned_model is not None
            or request.require_local or request.custom_agent is not None
            or deps.agentic_executor is None or not self._authors_files(self._resolve_agent(request))
        ):
            return False
        return not await deps.tools.runs_on_user_machine(self._tool_context(request, False))

    def _helper_bench(self, request: Any, names: Sequence[str]) -> Workbench | None:
        """A workbench for a helper on ``names``, where coding turns have one at all (ADR-089)."""
        limits = tuple(
            (name, min(limit, HELPER_PROMPT_TOKENS)) for name, limit in self._coding_limits(request, names)
        )
        if not limits or limits[0][1] <= self._max_prompt_tokens(request):
            return None
        return Workbench(
            limits=limits, count=self._deps.router.tokenizer(limits[0][0]).count, plan_tokens=_PLAN_TOKENS,
        )

    async def _part_tools(self, request: Any) -> tuple[Mapping[str, Any], ...]:
        """The turn's tools, and the ones only a helper is offered."""
        granted = await self._granted_declarations(request)
        have = {t.get("name") for t in granted}
        return (*granted, *(
            d for d in self._deps.tools.declarations(capabilities=request.capabilities)
            if d.get("name") in PART_OWN_TOOLS and d.get("name") not in have
        ))

    async def _with_part_handler(
        self, handlers: dict[StepKind, Any] | None, request: Any, message: str, plan: Any, context: Any,
        loop: Mapping[str, Any] | None, turn_id: Any, caller_context: Sequence[Any], approved: Any = None,
    ) -> dict[StepKind, Any] | None:
        """``handlers`` with the one that runs a helper, when ``plan`` has parts or may get them. Also puts
        the task's limit on the turn's gate, where the turn has one."""
        deps, budget = self._deps, current_turn_budget()
        divided = getattr(plan, "dividing", False) or any(
            s.kind is StepKind.DELEGATE for s in getattr(plan, "steps", ())
        )
        if loop is None or budget is None or not (divided or await self._leads(request)):
            return handlers
        settings = self._parallel_settings()
        limit = TaskLimit(settings.task_limit_usd if settings is not None else 0.0, budget, self._spent_before_usd())
        loop["gate"].over_task_limit = limit.reached
        if approved is not None:
            loop["gate"].approved_calls = lambda: approved.remaining
        if not divided or turn_id is None or deps.file_author is None:
            return handlers
        labels = {
            c.name: c.label or c.name
            for c in (getattr(getattr(deps.settings, "llm", None), "providers", ()) or ())
        }
        runner = PartRunner(
            planner=deps.planner, loop=deps.agentic_executor, author=deps.file_author, router=deps.router,
            prompts=deps.prompts, turns=self.active_turns, models=self._part_models(), context=context,
            gate=loop["gate"], budget=budget, hint=self._workload_hint(request),
            tools=await self._part_tools(request), capabilities=request.capabilities, turn_id=turn_id.value,
            message=message, limit=limit,
            label=lambda name: labels.get(name, name),
            bench_for=lambda names: self._helper_bench(request, names), bench=self._workbench(),
            reference=tuple((c.source or "context", c.content()) for c in caller_context if c.content()),
            tokens_left=request.coding_tokens_left, metrics=self._metrics,
            repository=request.chat_repo if is_repo_name(request.chat_repo) else "",
            folders=request.repository_look.text if request.repository_look is not None else "",
        )
        lookups = current_turn_lookups()
        if lookups is not None:
            lookups.parts = runner
        return {**(handlers or {}), StepKind.DELEGATE: runner}

    # -- what one task has cost, over every OK it waited for -----------------------------------

    @staticmethod
    def _spent_before_usd() -> float:
        lookups = current_turn_lookups()
        return lookups.spent_before_usd if lookups is not None else 0.0

    def _task_spent_usd(self) -> float:
        """What the task has cost up to now. Kept with a held call: the turn that resumes it is a new one,
        with a budget of its own, but the same task."""
        budget = current_turn_budget()
        return self._spent_before_usd() + (budget.cost_used_usd if budget is not None else 0.0)

    @staticmethod
    def _carry_task_spent(resume: Any) -> None:
        lookups = current_turn_lookups()
        if lookups is not None:
            lookups.spent_before_usd = resume.spent_usd

    @staticmethod
    def _alone_line(request: Any, message: str, outcome: Any, waiting: Any) -> str:
        """Why one agent did the whole task, for the end of its answer; ``""`` for a turn that helpers were not
        on offer for, that changed no file, or that is not finished."""
        plan, loop = getattr(outcome, "plan", None), getattr(outcome, "loop", None)
        if (
            plan is None or not plan.alone or waiting or request.response_schema is not None
            or loop is None or loop.stop_reason != "completed" or loop.undone
            or not any(s.tool in PART_WRITE_TOOLS and s.status is StepStatus.SUCCEEDED for s in plan.steps)
        ):
            return ""
        return Alone.of(plan.alone).line(reply_language(message, request.preferred_language))

    def _parts_summary(self) -> dict[str, Any] | None:
        """For the ``done`` frame: how a divided task ended, or ``None`` for any other turn."""
        lookups = current_turn_lookups()
        runner = lookups.parts if lookups is not None else None
        return runner.summary() if runner is not None else None
