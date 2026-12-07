"""Inspect task: the verified AURA logic dataset through a chosen reasoning path."""
from __future__ import annotations

import collections

from inspect_ai import Task, task
from inspect_ai.model import GenerateConfig, get_model
from inspect_ai.solver import Generate, TaskState, solver

from .. import paths as P
from ..adapters.context import REQUEST_OVERRIDES, USER_ID
from ..datasets.loader import read_items, to_dataset
from ..scoring.inspect_scorers import logic_scorer


def _majority(answers: list[str | None]) -> str | None:
    from ..scoring.core import extract_answer
    votes = collections.Counter(a for a in (extract_answer(x) for x in answers) if a)
    return votes.most_common(1)[0][0] if votes else None


async def _multi_turn(state: TaskState, item: dict, path) -> TaskState:
    """Earlier turns go to the same user and session; only the final turn's answer is graded.

    The setup turns are sent through the same adapter so memory is exercised exactly as a client would.
    A transport failure on any setup turn makes the item ``infra_error`` rather than a memory miss."""
    model = get_model()
    session = f"mem-{state.sample_id}"[:60]
    for text in item["turns"]:
        REQUEST_OVERRIDES.set({**path.overrides, "session_id": session})
        out = await model.generate(text, config=GenerateConfig(temperature=0.0, max_tokens=60))
        if out.error or (out.metadata or {}).get("infra_error"):
            state.output = out
            return state
    REQUEST_OVERRIDES.set({**path.overrides, "session_id": session})
    final = state.user_prompt.text
    state.output = await model.generate(final, config=GenerateConfig(temperature=0.0, max_tokens=400))
    return state


@solver
def run_path(path_name: str = "direct"):
    path = P.get(path_name)

    async def solve(state: TaskState, generate: Generate) -> TaskState:
        item = state.metadata["item"]
        base = state.user_prompt.text
        state.user_prompt.text = path.wrapper.format(prompt=base)
        # one synthetic AURA user per sample: no memory/session bleed between items
        USER_ID.set(f"logic-{state.sample_id}"[:40])
        REQUEST_OVERRIDES.set({**path.overrides, **item.get("request", {})})
        if item.get("turns"):
            return await _multi_turn(state, item, path)
        if path.samples == 1:
            return await generate(state, temperature=0.0 if path.temperature is None else path.temperature)
        # Self-consistency: sample the *same* prompt n times directly, so no assistant turn is appended
        # to the sample between draws, then vote on the parsed ANSWER values.
        model = get_model()
        prompt = list(state.messages)
        outs = []
        for _ in range(path.samples):
            REQUEST_OVERRIDES.set({**path.overrides, **state.metadata["item"].get("request", {})})
            outs.append(await model.generate(prompt, config=GenerateConfig(temperature=path.temperature, max_tokens=700)))
        good = [o for o in outs if not o.error and not (o.metadata or {}).get("infra_error")]
        if not good:
            state.output = outs[-1]
            return state
        maj = _majority([o.completion for o in good])
        from ..scoring.core import extract_answer
        pick = next((o for o in good if maj and extract_answer(o.completion) == maj), good[0])
        pick.metadata = {**(pick.metadata or {}), "self_consistency": {"n": len(good), "majority": maj,
                                                                       "agree": sum(extract_answer(o.completion) == maj for o in good)}}
        state.output = pick
        return state
    return solve


@task
def logic_audit(path: str = "direct", dataset: str = "aura-logic-v1", families: str = "", categories: str = "",
                variants: str = "", limit_per_category: int = 0, max_tokens: int = 400):
    items = read_items(dataset, [f for f in families.split(",") if f] or None,
                       [c for c in categories.split(",") if c] or None,
                       [int(v) for v in variants.split(",") if v] or None)
    if limit_per_category:
        seen: dict[str, int] = collections.Counter()
        keep = []
        for it in items:
            if seen[it["category"]] < limit_per_category:
                seen[it["category"]] += 1
                keep.append(it)
        items = keep
    return Task(dataset=to_dataset(items, dataset), solver=run_path(path), scorer=logic_scorer(),
                config=GenerateConfig(max_tokens=max_tokens), name=f"logic_audit-{path}")
