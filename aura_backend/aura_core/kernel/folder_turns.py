"""A turn that works in a folder on the person's own computer looks there first.

The app sends the folder with every message. The kernel opens it before the planner is asked anything, so
which project "the website" means is never a guess, and no model decides whether to look. What it reads and
what the planner is told are :mod:`aura_core.domain.folder`; the reading is ``look_in_folder``
(``tools/part_reading.py``), an ordinary registered tool, so it is checked, guarded and audited like one.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from ..domain.caller_context import CallerContext, split_context_text
from ..domain.delivery import SERVER_PLACES
from ..domain.errors import ToolTimeoutError
from ..domain.folder import LOOK_TOOL, FolderLook, folder_block, look_from, look_of_held_plan, shown_folder
from ..domain.folder_commit import COMMIT_TOOL
from ..domain.identifiers import ToolCallId
from ..domain.messages import ToolCall
from ..domain.parts import PART_OWN_TOOLS
from ..domain.repository_look import LOOK_REPOSITORY_TOOL
from ..observability.logging import get_logger

__all__ = ["FolderTurnsMixin", "folder_step_frame"]

logger = get_logger("kernel.folder_turns")

_LOOK = LOOK_TOOL
_SOURCE = "folder"
_MAX_PROBLEM = 200
#: Characters of the folder's own text in a plan's prompt: on a model with room for a project, and on a small
#: one, whose whole prompt is a few thousand tokens.
_PLAN_ROOM, _SMALL_PLAN_ROOM = 12_000, 2_000

#: The step the person sees, by language: while it looks, when it has, when it could not.
_STEP_WORDS = {
    "en": ("Looking in your folder", "Looked in your folder", "Could not open your folder"),
    "ar": ("النظر في مجلدك", "نظرت في مجلدك", "تعذر فتح مجلدك"),
}


#: Why it could not, where the computer itself said nothing.
_REASONS = {
    "en": {"offline": "Your computer isn't connected to AURA.",
           "no_answer": "Your computer didn't answer. AURA tried twice."},
    "ar": {"offline": "الكمبيوتر بتاعك مش متصل بـ AURA.",
           "no_answer": "الكمبيوتر بتاعك مردّش. AURA جرّبت مرتين."},
}
_OFFLINE = FolderLook(problem="the computer is not connected to AURA", reason="offline")
_NO_ANSWER = FolderLook(problem="the computer did not answer, and AURA tried twice", reason="no_answer")


def folder_step_frame(look: FolderLook | None, language: str, elapsed_ms: float = 0.0) -> dict[str, Any]:
    """The live step for the look: running first, then whether the folder opened."""
    running, done, failed = _STEP_WORDS.get(language, _STEP_WORDS["en"])
    reasons = _REASONS.get(language, _REASONS["en"])
    frame: dict[str, Any] = {"type": "step", "step_id": "folder", "kind": "folder"}
    if look is None:
        return {**frame, "status": "running", "description": running, "detail": "", "elapsed_ms": 0.0}
    return {**frame, "status": "failed" if look.problem else "succeeded",
            "description": failed if look.problem else done,
            "detail": reasons.get(look.reason) or look.problem or ", ".join(look.found),
            **({"reason": look.reason} if look.reason else {}), "elapsed_ms": round(elapsed_ms, 2)}


class FolderTurnsMixin:
    """Methods of :class:`~aura_core.kernel.kernel.AIKernel`; uses its ``_deps``."""

    def _folder_of(self, request: Any) -> str | None:
        """The folder this turn works in, or ``None``: only the Engineer's turns have the tools for one."""
        if not request.use_tools or not shown_folder(request.workspace_root):
            return None
        if self.place_of(request) in SERVER_PLACES:
            return None  # sent to GitHub or the cloud, so the folder is not where it works
        agent = self._resolve_agent(request)
        if agent is None or "engineer" not in (agent.id, self._base_agent_id(request, agent)):
            return None
        return request.workspace_root

    async def _folder_tools_kept_back(self, request: Any) -> frozenset[str]:
        """The reading tools this turn's own agent is not offered. ``search_code`` only where the look found
        that the computer searches by itself: with an older AURA there it would run a command. A cloud turn
        on a repository reads and searches with them: what they return names files plainly, which a command's
        output does not."""
        if self._repository_of(request) is not None:
            return frozenset({_LOOK, LOOK_REPOSITORY_TOOL, COMMIT_TOOL})
        if self._folder_of(request) is None or not await self._desktop_active(request.user_id):
            return PART_OWN_TOOLS | {_LOOK, LOOK_REPOSITORY_TOOL, COMMIT_TOOL}
        can_search = request.folder_look is not None and request.folder_look.can_search
        mine = frozenset({_LOOK, LOOK_REPOSITORY_TOOL})
        return mine if can_search else mine | {"search_code"}

    async def _look_in_folder(self, request: Any, tainted: bool) -> FolderLook:
        """Open the folder and read the files that say what the project is. Never raises: a folder that
        cannot be opened is an answer too, and the person is told it."""
        if not await self._desktop_active(request.user_id):
            return _OFFLINE
        # A context of its own: whether what was read taints the turn is decided in `_after_look`, and this
        # one tool is no part of what the agent may ask for.
        context = self._tool_context(request, tainted)
        context.allowed_tools, context.allowed_tool_prefixes = frozenset({_LOOK}), frozenset()
        result = None
        for _ in range(2):  # a computer that was asleep, or busy, answers the second time
            try:
                result, _report = await self._deps.tools.execute(
                    ToolCall(id=ToolCallId("folder_look"), name=_LOOK, arguments={}), context,
                    capabilities=request.capabilities,
                )
            except Exception:  # noqa: BLE001
                logger.warning("the first look at the folder failed", exc_info=True)
                return FolderLook(problem="AURA could not reach it")
            if result.ok or result.error_kind != ToolTimeoutError.kind:
                break
        else:
            return _NO_ANSWER if await self._desktop_active(request.user_id) else _OFFLINE
        if not result.ok:
            # The registry's words are for the model and name the tool; what the computer said comes after.
            said = " ".join(result.content.replace("`", "'").split()).removeprefix(f"The '{_LOOK}' tool failed: ")
            return FolderLook(problem=said[:_MAX_PROBLEM] or "AURA could not reach it")
        return look_from(result.content)

    def _after_look(
        self, request: Any, look: FolderLook, caller_context: Sequence[CallerContext], tainted: bool,
    ) -> tuple[Any, tuple[CallerContext, ...], bool]:
        """The turn with what the look found.

        Text from a file taints the turn (ADR-006), and a tainted turn asks before each command on the
        person's computer. From a phone or the web every command asks anyway, so the text is used. At the
        computer, in a turn nothing has tainted yet, it would add questions the person does not get today:
        there only the names of the files are used, and a planned step reads what it needs."""
        if look.text and not tainted and request.origin != "remote":
            look = replace(look, text="")
        entries = tuple(
            CallerContext.of(id=f"folder.look.{i}", text=part, source=_SOURCE)
            for i, part in enumerate(split_context_text(look.text)) if part.strip()
        )
        return replace(request, folder_look=look), (*caller_context, *entries), tainted or bool(entries)

    def _folder_for_plan(self, request: Any) -> str:
        """What the planner is told about the folder; empty for a turn without one."""
        if self._folder_of(request) is None:
            return ""
        return folder_block(request.workspace_root, request.folder_look or FolderLook(),
                            room=_PLAN_ROOM if self._workbench() is not None else _SMALL_PLAN_ROOM)

    def _folder_of_held(self, request: Any, resume: Any) -> Any:
        """An approved turn carries its plan on and does not look again; what the look found about the
        computer decides which reading tools a new plan of it may use."""
        look = look_of_held_plan(getattr(getattr(getattr(resume, "plan", None), "goal", None), "folder", "") or "")
        return request if look is None else replace(request, folder_look=look)

    @staticmethod
    def _folder_notes(look: FolderLook) -> list[str]:
        """For the answer, when the folder did not open: said by the system, so the model does not guess."""
        if not look.problem:
            return []
        return [
            "Execution note (from the system, not from a tool). The folder the person opened on their computer "
            f"could not be opened: {look.problem}. You have seen none of its files. Say that plainly and what "
            "they can do about it. Do not describe the project and do not ask which project they mean."
        ]

    @staticmethod
    def _answered_steps(plan: Any, summary: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[Any]]:
        """``summary`` and frames once the answer is written: the plan's closing step *is* the answer. No
        executor runs it, so it ended as skipped and a finished turn read "3 of 4"."""
        from ..domain.planning import StepKind, StepStatus
        from .web_turns import WebTurnsMixin

        steps = getattr(plan, "steps", ())
        held_up = WebTurnsMixin._answers_held_up_by_web(steps)  # pages that failed; the answer was written
        written = {s.id.value: s for s in steps
                   if (s.kind is StepKind.RESPOND and s.status is StepStatus.SKIPPED) or s.id.value in held_up}
        rows = [{**row, "status": str(StepStatus.SUCCEEDED)} if row.get("id") in written else dict(row)
                for row in summary]
        frames = [{"type": "step", "step_id": key, "kind": str(step.kind), "status": str(StepStatus.SUCCEEDED),
                   "description": step.description, "detail": "", "elapsed_ms": 0.0}
                  for key, step in written.items()]
        return rows, frames
