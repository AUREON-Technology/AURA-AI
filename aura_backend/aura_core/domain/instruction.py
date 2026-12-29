"""An instruction a person sends to a turn that is already running (ADR-059). Stdlib only."""

from __future__ import annotations

__all__ = ["Instruction"]


class Instruction(str):
    """The instruction's text, with the id the sender gave it (or ``""``).

    A string, because that is what the loop plans with; the id only goes back in the ``redirected``
    frame, so the app can tell which of its messages was taken and send the others after the turn."""

    id: str = ""

    @classmethod
    def of(cls, text: str, instruction_id: str | None = None) -> "Instruction":
        made = cls(text)
        made.id = instruction_id or ""
        return made
