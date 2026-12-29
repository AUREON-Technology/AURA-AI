"""The Engineer's file author: one file's contents per ``generate`` step (ADR-062).

Before this, the only channel a file's contents could travel through was the planner's own JSON
(``write_file``'s ``content`` argument), capped at 700/1,200 output tokens for the whole plan --
enough to edit a file, never to write a project (audit COMP-002). ``ExecutionEngine`` always
dispatched non-tool steps to a handler, but no caller passed one.

Now an Engineer plan says ``generate {path, instructions}`` and then
``write_file {path, content: "${sN.output}"}``. This module answers the first: it asks the model
for that one file, in a call of its own, sized like the planner call (700 tokens, or what the
provider can finish in time: ``AURA_ENGINEER_AUTHOR_MAX_TOKENS``). The second is an ordinary tool
step, so the write still goes through the registry, the tool policy, the workspace boundary and
the turn's taint, exactly as a planned write always has. Nothing here touches a file.

Trust (ADR-006): the reference material handed to the author -- the approved plan, a caller's
context -- is DATA, fenced with a nonce of this call's own, never instructions. What the model
writes is file content, and like any other content it reaches the user's repository only through
the separately confirmed push, commit and pull request (D-7).
"""

from __future__ import annotations

import re
import secrets
from dataclasses import replace
from typing import Any, Sequence

from ..domain.context import _head_and_tail, fence_untrusted
from ..domain.errors import ExecutionError
from ..domain.llm import CompletionRequest, SamplingParams
from ..domain.messages import Conversation, Message
from ..domain.planning import PlanStep

__all__ = ["FileAuthor", "earlier_outputs", "strip_wrapping_fence"]

_OUTPUT_REFERENCE = re.compile(r"\$\{([A-Za-z0-9_-]+)\.output\}")


def earlier_outputs(step: PlanStep, plan: Any, *, max_chars: int) -> tuple[PlanStep, list[tuple[str, str]]]:
    """``step`` with each ``${sN.output}`` in its instructions replaced by a plain mention of that step,
    and the outputs themselves as ``(source, text)`` reference material (ADR-089).

    The author used to receive the reference as literal text. It is not put into the instructions either:
    an output is whatever a file or a page said, and belongs inside the DATA fence."""
    text = str(step.arguments.get("instructions") or "")
    done = {s.id.value: s for s in getattr(plan, "steps", ()) if s.result}
    found: list[tuple[str, str]] = []
    for name in dict.fromkeys(_OUTPUT_REFERENCE.findall(text)):
        if name in done and max_chars > 0:
            result = str(done[name].result)
            if len(result) > max_chars:
                result = _head_and_tail(result, max_chars)
            max_chars -= len(result)
            found.append((f"output of step {name}", result))
    if text:
        text = _OUTPUT_REFERENCE.sub(lambda m: f"(the output of step {m.group(1)}, given as reference)", text)
        step = replace(step, arguments={**step.arguments, "instructions": text})
    return step, found

#: One Markdown fence wrapping the whole answer: ```lang ... ``` and nothing outside it.
_WRAPPING_FENCE = re.compile(r"\A\s*```[^\n`]*\n(?P<body>.*?)\n?```\s*\Z", re.S)


_CURRENT_FILE = (
    "If the blocks above show this file, its latest version there is what you are changing: keep every "
    "part of it that this step does not ask you to change."
)


def strip_wrapping_fence(text: str) -> str:
    """Remove one fence a model wrapped the whole file in, despite being told not to.

    Only a fence that opens the answer and closes it is removed: a README whose *contents*
    include a fenced block is kept exactly as written. The body keeps one trailing newline."""
    match = _WRAPPING_FENCE.match(text)
    if match is None:
        return text
    body = match.group("body")
    if "```" in body:
        # The "wrapper" also closes and reopens inside: it is content with fences, not a wrapper.
        return text
    return body if body.endswith("\n") else body + "\n"


class FileAuthor:
    """Writes one file's contents for a ``generate`` step. Holds no state between calls."""

    def __init__(
        self,
        router: Any,
        prompts: Any,
        *,
        max_tokens: int = 700,
        preferred_max_tokens: int = 4096,
        timeout_s: float | None = None,
        policy: Any = None,
    ) -> None:
        self._router = router
        self._prompts = prompts
        self._max_tokens = max_tokens
        self._preferred = max(max_tokens, preferred_max_tokens)
        self._timeout_s = timeout_s
        self._policy = policy

    async def author(
        self,
        step: PlanStep,
        *,
        goal: str,
        planned_paths: Sequence[str] = (),
        context: Sequence[tuple[str, str]] = (),
        workbench: Any = None,
    ) -> str:
        """The file's contents. Raises ``ExecutionError`` for a step without a path or
        instructions, and for an answer with nothing in it -- the step then fails, its
        ``write_file`` is blocked, and the agent loop replans; an empty file is never written.

        ``context`` is ``(source, text)`` pairs of reference material, fenced here as DATA.
        ``workbench`` (ADR-089) puts the session's files and output in front of the request, so an
        existing file is rewritten from what it says now."""
        path = str(step.arguments.get("path") or "").strip()
        instructions = str(step.arguments.get("instructions") or step.description or "").strip()
        if not path or not step.arguments.get("instructions"):
            raise ExecutionError(
                "a generate step needs a path and instructions",
                details={"step": step.id.value, "reason": "author_arguments_missing"},
            )
        nonce = secrets.token_hex(8)
        fenced = "\n".join(
            fence_untrusted(text, nonce=nonce, source=source) for source, text in context if text
        )
        others = "\n".join(p for p in planned_paths if p and p != path)
        rendered = self._prompts.render(
            "task.author_file",
            {
                "goal": goal, "path": path, "instructions": instructions,
                "files": others, "context": fenced, "nonce": nonce,
            },
        )
        job = Message.user(rendered.text if workbench is None else f"{rendered.text}\n\n{_CURRENT_FILE}")
        request: dict[str, Any] = {
            "conversation": (
                Conversation.of([job]) if workbench is None else workbench.conversation(job)
            ),
            "sampling": SamplingParams(temperature=0.2, max_output_tokens=self._max_tokens),
            # Sized exactly as the planner call is (CLAUDE.md): 700 on a provider that cannot
            # finish more inside its deadline (the CPU tier), more on one that declares it can.
            "preferred_max_output_tokens": self._preferred,
            "policy": self._policy,
            "metadata": {"purpose": "engine"},
        }
        if self._timeout_s is not None:
            request["timeout_s"] = self._timeout_s
        response = await self._router.complete(CompletionRequest(**request))
        text = strip_wrapping_fence(str(getattr(response, "text", "") or ""))
        if not text.strip():
            raise ExecutionError(
                f"the model wrote nothing for {path}",
                details={"step": step.id.value, "reason": "author_empty", "path": path},
            )
        return text
