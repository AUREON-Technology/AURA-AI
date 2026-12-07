"""Load versioned JSONL items into Inspect samples. Items are the unit of truth; Inspect gets a view."""
from __future__ import annotations

import json
from pathlib import Path

from inspect_ai.dataset import MemoryDataset, Sample

DATA = Path(__file__).resolve().parents[2] / "data"
ANSWER_RULE = ("\n\nEnd your reply with one line of the form `ANSWER: <value>`. "
               "Only that line is graded; explanations earn no credit.")


def read_items(dataset: str = "aura-logic-v1", families: list[str] | None = None,
               categories: list[str] | None = None, variants: list[int] | None = None) -> list[dict]:
    if dataset == "aura-memory-v1":
        from . import memory_cases
        return [i for i in memory_cases.build() if (not categories or i["category"] in categories)
                and (variants is None or i.get("variant", 0) in variants)]
    if dataset in ("aura-context-v1", "aura-tools-v1"):
        from . import context_cases, tool_cases
        items = (context_cases if dataset == "aura-context-v1" else tool_cases).build()
        return [i for i in items if (not categories or i["category"] in categories)
                and (variants is None or i.get("variant", 0) in variants)]
    if dataset.startswith("ext:"):
        from .external import load as load_external
        items = load_external(dataset[4:])
        if categories:
            items = [i for i in items if i["category"] in categories]
        return items
    root = DATA / dataset
    items: list[dict] = []
    for f in sorted(root.glob("*.jsonl")):
        if families and f.stem not in families:
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            it = json.loads(line)
            if categories and it["category"] not in categories:
                continue
            if variants is not None and it.get("variant", 0) not in variants:
                continue
            items.append(it)
    return items


def render_prompt(item: dict) -> str:
    return f"{item['instructions']}\n\n{item['prompt']}{ANSWER_RULE}"


def to_dataset(items: list[dict], name: str = "aura-logic-v1") -> MemoryDataset:
    samples = [Sample(id=it["id"], input=render_prompt(it), target=str(it["target"]),
                      metadata={"item": it, "category": it["category"], "family": it["family"],
                                "group": it["group"], "variant": it.get("variant", 0), "depth": it.get("depth", 0)})
               for it in items]
    return MemoryDataset(samples, name=name)
