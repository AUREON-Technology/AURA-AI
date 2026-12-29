"""How a coding turn ends when it cannot do, or cannot finish, what was asked.

Two endings a person used to read as "Finished":

* **no allowance left to plan with**: no step ran, yet a backup model wrote a full answer from what was
  said earlier, as if the project had just been read. :func:`allowance_spent` recognises it and the turn
  says so instead (:func:`allowance_answer`), with no generation at all;
* **an answer cut by its own size limit**: :func:`stream_whole_answer` asks for the rest, twice at most,
  and reports when that was still not enough.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, replace
from typing import Any

from ..domain.errors import AuraError, PlanningError, UserQuotaExhaustedError
from ..domain.llm import CompletionRequest, FinishReason, StreamChunk
from ..domain.messages import Message

__all__ = ["MAX_CARRY_ONS", "AnswerEnd", "allowance_answer", "allowance_spent", "fixed_stream",
           "stream_whole_answer"]

logger = logging.getLogger(__name__)

#: How often one answer is carried on by itself. Each is a whole generation the person pays for.
MAX_CARRY_ONS = 2
#: Less room than this for the rest is not worth a request.
_MIN_ROOM_TOKENS = 256

CARRY_ON = (
    "Your answer was cut off by its size limit. Continue it from exactly where it stopped, in the same "
    "language and format. Do not repeat anything, do not apologise and do not mention the cut. If it "
    "stopped inside a code block or a table, continue inside it without opening it again."
)

_ALLOWANCE = {
    "en": (
        "Today's allowance is used up, so I didn't open your project or run any step for this message. "
        "Send it again after the allowance resets."
    ),
    "ar": (
        "حد الاستخدام بتاع النهارده خلص، فمافتحتش مشروعك ومانفذتش أي خطوة في الرسالة دي. "
        "ابعتها تاني بعد ما الحد يتجدد."
    ),
}


def allowance_spent(exc: BaseException) -> Mapping[str, Any] | None:
    """What is known about the allowance (``reset_at``) when ``exc`` says the turn could not be *planned*
    because this person's is used up, else ``None``.

    Only the planner's own report counts: it comes before any step, so "nothing was opened" is true. A
    model that could still plan would have been used, so this is never one provider's trouble."""
    if isinstance(exc, PlanningError) and exc.details.get("reason") == UserQuotaExhaustedError.kind:
        return exc.details
    return None


def allowance_answer(language: str | None) -> str:
    """The turn's whole answer, for the history and for an app that shows no card."""
    return _ALLOWANCE["ar" if language == "ar" else "en"]


async def fixed_stream(text: str) -> AsyncIterator[StreamChunk]:
    """``text`` as an answer's stream, with no model behind it."""
    yield StreamChunk(delta=text)


@dataclass(slots=True)
class AnswerEnd:
    """How a streamed answer ended; filled in by :func:`stream_whole_answer`."""

    #: The last part hit its size limit, so the text stops short.
    cut: bool = False
    carried_on: int = 0


async def stream_whole_answer(
    router: Any, completion: CompletionRequest, end: AnswerEnd, *, budget: Any, carry_ons: int = MAX_CARRY_ONS,
) -> AsyncIterator[StreamChunk]:
    """The router's stream of ``completion``, carried on when the answer is cut by its size limit.

    The parts follow each other as one stream. A failure of the first part is the caller's, as before. A
    failure while carrying on is not: what was already streamed is a real answer, only a short one, so it
    ends there with ``end.cut`` set."""
    said: list[str] = []
    provider: str | None = None
    request = completion
    while True:
        finish: FinishReason | None = None
        try:
            async for chunk in router.stream(request, budget=budget):
                if chunk.delta:
                    said.append(chunk.delta)
                finish = chunk.finish_reason or finish
                provider = chunk.provider or provider
                yield chunk
        except AuraError as exc:
            if not end.carried_on:
                raise
            logger.warning("could not carry the answer on", extra={"error": exc.kind})
            return  # `end.cut` still stands from the part before
        text = "".join(said)
        end.cut = finish is FinishReason.LENGTH and bool(text.strip())
        if not end.cut or end.carried_on >= carry_ons:
            return
        longer = _carry_on(router, completion, text, provider)
        if longer is None:
            return
        request = longer
        end.carried_on += 1


def _carry_on(
    router: Any, completion: CompletionRequest, text: str, provider: str | None
) -> CompletionRequest | None:
    """``completion`` with what was said so far and the ask for the rest, or ``None`` when the model that
    wrote it has no room left for either."""
    conversation = completion.conversation.append(Message.assistant(text), Message.user(CARRY_ON))
    sampling = completion.sampling
    writer = router.get(provider) if provider else None
    if writer is not None:
        window = writer.capabilities.context_window
        room = int(window * 0.95) - conversation.for_provider(provider).approx_tokens()
        if room < _MIN_ROOM_TOKENS:
            return None
        sampling = replace(sampling, max_output_tokens=min(sampling.max_output_tokens or room, room))
    return replace(completion, conversation=conversation, sampling=sampling)
