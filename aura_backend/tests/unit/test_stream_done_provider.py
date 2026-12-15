"""The streamed ``done`` frame names the provider and model that answered, like ``run`` does."""

from __future__ import annotations

from aura_core.domain.identifiers import SessionId, UserId
from aura_core.kernel import TurnRequest


async def test_done_frame_names_provider_and_model(container) -> None:
    await container.startup()
    frames = [f async for f in container.kernel.stream(TurnRequest(
        message="hello", user_id=UserId("stream-user"), session_id=SessionId("stream-session"),
        plan=False, use_tools=False, use_knowledge=False, use_memory=False))]
    done = frames[-1]
    assert done["type"] == "done"
    assert done["provider"] == "echo"
    assert isinstance(done["model"], str) and done["model"]
