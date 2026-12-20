"""Whether a message asks for something only the web can answer -- see ``domain/web_intent.py``.

The logic lives in ``domain`` because both ``planning`` and ``agents.routing`` need it, and
``agents`` may not import ``tools`` (it would join the dependency knot,
``tests/architecture/test_engine_boundaries.py``). This module keeps the old import path.
"""

from __future__ import annotations

from ..domain.web_intent import (
    EARLIER_MARK,
    WEB_TOOLS_BY_PREFERENCE,
    has_strong_web_intent,
    has_web_intent,
    matching_web_tool,
    with_earlier_question,
)

__all__ = [
    "EARLIER_MARK",
    "WEB_TOOLS_BY_PREFERENCE",
    "has_strong_web_intent",
    "has_web_intent",
    "matching_web_tool",
    "with_earlier_question",
]
