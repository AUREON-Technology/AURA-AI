"""A coding turn in the cloud looks at its repository before the planner is asked anything.

The person picked the repository for the session, so AURA copies it into the session's own workspace when it
is not there yet and reads which folders it has, without asking. What the planner is told is
:mod:`aura_core.domain.repository_look`; the reading is ``look_in_repository`` (``tools/repository_look.py``).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any, Sequence

from ..domain.caller_context import CallerContext, split_context_text
from ..domain.delivery import is_repo_name
from ..domain.errors import ToolTimeoutError
from ..domain.identifiers import ToolCallId
from ..domain.messages import ToolCall
from ..domain.repository_look import (
    LOOK_REPOSITORY_TOOL, RepositoryLook, repository_block, repository_look_from, search_words,
)
from ..observability.logging import get_logger
from ..text.timezone import resolve_timezone

__all__ = ["RepositoryTurnsMixin", "stand_in_step_frame"]

logger = get_logger("kernel.repository_turns")

#: Characters of the look in a plan's prompt, on a model with room for a project and on a small one.
_PLAN_ROOM, _SMALL_PLAN_ROOM = 12_000, 3_000
#: And beside the answer, which mostly needs the names.
_ANSWER_ROOM = 4_000


def stand_in_step_frame(stand_in: Any, language: str | None, zone: str | None) -> dict[str, Any] | None:
    """The step that says another model does a coding turn's work, and until when, because the usual one is
    at its limit. A backup may code noticeably worse, and the person can choose to wait (Dec 31)."""
    if not stand_in:
        return None
    try:
        at = datetime.fromisoformat(str(stand_in.get("retry_at"))) if zone else None
    except ValueError:
        at = None
    clock = ""
    if at is not None:
        local = at.astimezone(resolve_timezone(zone))
        half = ("ص", "م")[local.hour >= 12] if language == "ar" else ("AM", "PM")[local.hour >= 12]
        clock = f"{local.hour % 12 or 12}:{local.minute:02d} {half}"
    if language == "ar":
        words = "موديل احتياطي بيشتغل على الطلب ده" + (f" لحد {clock}" if clock else "")
        detail = "الموديل الأساسي وصل لحد استخدامه دلوقتي."
    else:
        words = "A backup model is doing this work" + (f" until {clock}" if clock else "")
        detail = "The usual model has reached its limit for now."
    return {"type": "step", "step_id": "stand_in", "kind": "model", "status": "succeeded",
            "description": words, "detail": detail, "elapsed_ms": 0.0}


class RepositoryTurnsMixin:
    """Methods of :class:`~aura_core.kernel.kernel.AIKernel`; uses its ``_deps``."""

    def _repository_of(self, request: Any) -> str | None:
        """The repository this turn works on in a cloud workspace, or ``None``. A helper has the look of
        the agent that called it, and a build task (``delivery``) starts from its own instructions."""
        if (
            not request.use_tools or request.delegation_depth or request.delivery
            or self.place_of(request) != "cloud" or not is_repo_name(request.chat_repo)
        ):
            return None
        tools = self._deps.tools
        if tools is None or LOOK_REPOSITORY_TOOL not in tools or not self._has_server_sandbox():
            return None
        agent = self._resolve_agent(request)
        if agent is None or "engineer" not in (agent.id, self._base_agent_id(request, agent)):
            return None
        return request.chat_repo

    async def _look_in_repository(self, request: Any, tainted: bool) -> RepositoryLook:
        """Never raises: a repository that cannot be looked at is told to the planner, which then looks for
        itself step by step."""
        context = self._tool_context(request, tainted)
        context.allowed_tools, context.allowed_tool_prefixes = frozenset({LOOK_REPOSITORY_TOOL}), frozenset()
        try:
            result, _report = await self._deps.tools.execute(
                ToolCall(id=ToolCallId("repository_look"), name=LOOK_REPOSITORY_TOOL,
                         arguments={"words": list(search_words(request.message))}),
                context, capabilities=request.capabilities,
            )
        except Exception:  # noqa: BLE001
            logger.warning("the first look at the repository failed", exc_info=True)
            return RepositoryLook(problem="AURA could not reach it")
        if result.ok:
            return repository_look_from(result.content)
        if result.error_kind == ToolTimeoutError.kind:
            return RepositoryLook(problem="it did not answer in time")
        # The registry's words are for the model and name the tool; what went wrong comes after them.
        said = " ".join(result.content.replace("`", "'").split())
        return RepositoryLook(
            problem=said.removeprefix(f"The '{LOOK_REPOSITORY_TOOL}' tool failed: ")[:200] or "AURA could not reach it")

    @staticmethod
    def _after_repository_look(
        request: Any, look: RepositoryLook, caller_context: Sequence[CallerContext], tainted: bool,
    ) -> tuple[Any, tuple[CallerContext, ...], bool]:
        """The turn with what the look found. The repository's text taints the turn (ADR-006), as the first
        command in it always did."""
        entries = tuple(
            CallerContext.of(id=f"repository.look.{i}", text=part, source="repository")
            for i, part in enumerate(split_context_text(look.text[:_ANSWER_ROOM])) if part.strip()
        )
        return replace(request, repository_look=look), (*caller_context, *entries), tainted or bool(look.text)

    def _repository_for_plan(self, request: Any) -> str:
        return repository_block(request.repository_look,
                                room=_PLAN_ROOM if self._workbench() is not None else _SMALL_PLAN_ROOM)
