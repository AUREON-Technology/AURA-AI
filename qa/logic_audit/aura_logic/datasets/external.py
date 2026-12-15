"""Loaders for the fetched public benchmarks, emitting the same item schema as ``aura-logic-v1``.

Every loader first calls ``fetch.verify_lock`` (SHA-256 of every pinned file), so a run can never be
scored against silently altered data. Subsampling is deterministic (seeded, stratified by category) and the
sample size is part of the item ids, so two runs compare like for like. Labels are the benchmark's own;
nothing here relabels or "improves" them, and no formal engine re-verifies them (we report that plainly).
"""
from __future__ import annotations

import glob
import json
import random
from pathlib import Path

from .fetch import LOCK, verify_lock

PER_CATEGORY = 8


def _meta(name: str) -> dict:
    e = json.loads(LOCK.read_text())["datasets"][name]
    return {"repo": e["repo"], "revision": e["revision"], "license": e["license"]}


def _item(name: str, i: str, category: str, fmt: str, target: str, instructions: str, prompt: str, depth: int = 0) -> dict:
    return {"id": f"{name}-{i}", "dataset": f"ext:{name}", "family": name, "category": category, "group": f"{name}-{i}",
            "variant": 0, "depth": depth, "answer_format": fmt, "target": target, "instructions": instructions,
            "prompt": prompt, "tags": ["external"], "seed": 0, "witness": {"kind": "external", "source": _meta(name)}}


def _stratify(rows: list[dict], per_category: int, seed: int) -> list[dict]:
    rng, by = random.Random(seed), {}
    for r in rows:
        by.setdefault(r["category"], []).append(r)
    out = []
    for cat in sorted(by):
        grp = by[cat]
        rng.shuffle(grp)
        out += grp[:per_category]
    return out


def logicbench(per_category: int = PER_CATEGORY, seed: int = 0) -> list[dict]:
    root, rows = verify_lock("logicbench"), []
    for f in sorted(glob.glob(str(root / "data" / "**" / "data_instances.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        for si, sample in enumerate(d["data_samples"]):
            for qi, qa in enumerate(sample.get("qa_pairs", [])):
                if str(qa.get("answer", "")).lower() not in ("yes", "no"):
                    continue          # LogicBench-MCQA style rows are not part of the yes/no task
                rows.append(_item("logicbench", f"{d['type']}.{d['axiom']}.{si}.{qi}", f"{d['type']}/{d['axiom']}", "yesno",
                                  qa["answer"].capitalize(), "Answer with exactly one of: Yes, No.",
                                  f"Context: {sample['context']}\n\nQuestion: {qa['question']}"))
    return _stratify(rows, per_category, seed)


def folio(per_category: int = 0, seed: int = 0) -> list[dict]:
    root = verify_lock("folio")
    rows = []
    for ln in (root / "folio_v2_validation.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(ln)
        prem = r["premises"].strip().split("\n")
        rows.append(_item("folio", str(r["example_id"]), "folio_fol_entailment", "label3_fol", r["label"],
                          "Answer with exactly one of: True, False, Uncertain (Uncertain means the premises do not settle it).",
                          "Premises:\n" + "\n".join(f"{n}. {p}" for n, p in enumerate(prem, 1)) +
                          f"\n\nQuestion: given only these premises, is this conclusion true?\n{r['conclusion'].strip()}", depth=len(prem)))
    random.Random(seed).shuffle(rows)
    return rows[:per_category] if per_category else rows


def ruletaker(per_category: int = PER_CATEGORY, seed: int = 0) -> list[dict]:
    import pyarrow.parquet as pq
    root, rows = verify_lock("ruletaker"), []
    for r in pq.read_table(glob.glob(str(root / "data" / "dev-*.parquet"))[0]).to_pylist():
        rows.append(_item("ruletaker", f"{len(rows)}", r["config"], "entail", r["label"].capitalize(),
                          "Answer with exactly one of: Entailment, Not entailment. Use only the facts and rules given; "
                          "'Not entailment' means the statement cannot be derived from them.",
                          f"Facts and rules: {r['context']}\n\nStatement: {r['question']}"))
    return _stratify(rows, per_category, seed)


def acpbench(per_category: int = PER_CATEGORY, seed: int = 0) -> list[dict]:
    import pyarrow.parquet as pq
    root, rows = verify_lock("acpbench"), []
    for f in sorted(glob.glob(str(root / "acp_*" / "test.parquet"))):
        for r in pq.read_table(f).to_pylist():
            mcq = "choices" in r
            rows.append(_item("acpbench", str(r["id"]), r["group"], "letter" if mcq else "yesno", str(r["answer"]).upper() if mcq else str(r["answer"]).capitalize(),
                              "Answer with the letter of the single correct choice (A, B, C or D)." if mcq else "Answer with exactly one of: Yes, No.",
                              f"{r['context']}\n\nQuestion: {r['question']}"))
    return _stratify(rows, per_category, seed)


LOADERS = {"logicbench": logicbench, "folio": folio, "ruletaker": ruletaker, "acpbench": acpbench}


def load(name: str, per_category: int | None = None, seed: int = 0) -> list[dict]:
    if name not in LOADERS:
        raise ValueError(f"unknown external dataset {name!r}; available: {sorted(LOADERS)}")
    return LOADERS[name](*(() if per_category is None else (per_category,)), seed=seed)
