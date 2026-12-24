"""Which models a person may choose by name (owner decision 2026-12-24, chat-model-picker plan).

One price line for everybody, set in the console: a model that costs more than either price is neither
listed nor accepted. A SuperAdmin can also hide a single model. The rule itself is in ``llm/choices.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

__all__ = [
    "DEFAULT_PICKER_MAX_INPUT_USD_PER_M",
    "DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M",
    "MODEL_USES",
    "ModelChoicePolicy",
]

#: The highest price, in USD per million tokens, a model on offer may have.
DEFAULT_PICKER_MAX_INPUT_USD_PER_M = 2.0
DEFAULT_PICKER_MAX_OUTPUT_USD_PER_M = 10.0

#: What a model can be described as good for. Codes, not words: each app shows them in its own language.
MODEL_USES = frozenset({
    "all_round", "short_questions", "quick_writing", "careful_writing", "reasoning", "languages", "coding",
})


@dataclass(frozen=True, slots=True)
class ModelChoicePolicy:
    """What the console set. A price left at ``None`` follows the deployment's own setting."""

    max_input_usd_per_m: float | None = None
    max_output_usd_per_m: float | None = None
    hidden: frozenset[str] = field(default_factory=frozenset)
    updated_at: datetime | None = None
    updated_by: str = ""
