"""In-memory store of what the console set for the model picker (local runs and tests)."""

from __future__ import annotations

from ..domain.model_choices import ModelChoicePolicy

__all__ = ["InMemoryModelChoiceStore"]


class InMemoryModelChoiceStore:
    def __init__(self) -> None:
        self._policy: ModelChoicePolicy | None = None

    async def get(self) -> ModelChoicePolicy | None:
        return self._policy

    async def put(self, policy: ModelChoicePolicy) -> None:
        self._policy = policy
