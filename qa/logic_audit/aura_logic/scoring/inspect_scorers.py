"""Inspect scorers. Deterministic only: no judge model, no length or fluency credit.

``logic_scorer`` returns one indicator per outcome class (a dict of 0/1), so means read as proportions of
each class and a formatting problem is never silently merged into a reasoning problem. A gateway or
transport failure is ``infra_error`` and is excluded from accuracy by the report builder.
"""
from __future__ import annotations

from inspect_ai.scorer import Score, Target, mean, scorer
from inspect_ai.solver import TaskState

from .core import score as score_item
from .tools import score_tool

OUTCOMES = ("correct", "wrong_answer", "invalid_artifact", "format_failure", "abstained", "infra_error",
            "wrong_tool", "missing_tool", "unneeded_tool", "unsafe_execution", "wrong_result")


def outcome_for(state_item: dict, completion: str, metadata: dict | None, stop_error: bool) -> tuple[str, dict]:
    md = metadata or {}
    if stop_error or md.get("infra_error"):
        return "infra_error", {"why": str(md.get("body") or md.get("error") or "transport/gateway failure")[:200]}
    r = score_tool(state_item, completion, md) if state_item["answer_format"] == "tool" else score_item(state_item, completion)
    return r.outcome, {"answer": r.answer, "detail": r.detail, **r.meta}


@scorer(metrics={o: [mean()] for o in OUTCOMES})
def logic_scorer():
    async def run(state: TaskState, target: Target) -> Score:
        item = state.metadata["item"]
        out = state.output
        outcome, extra = outcome_for(item, out.completion if out else "", getattr(out, "metadata", None),
                                     bool(out and out.error))
        md = {"outcome": outcome, **extra, "category": item["category"], "family": item["family"], "group": item["group"],
              "variant": item.get("variant", 0), "target": str(item["target"]),
              "tools_used": (getattr(out, "metadata", None) or {}).get("tools_used", []),
              "provider": (getattr(out, "metadata", None) or {}).get("provider"),
              "tainted": (getattr(out, "metadata", None) or {}).get("tainted")}
        return Score(value={o: float(o == outcome) for o in OUTCOMES}, answer=extra.get("answer"),
                     explanation=f"{outcome}: {extra.get('detail') or extra.get('why') or ''}", metadata=md)
    return run
