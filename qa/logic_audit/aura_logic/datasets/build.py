"""Build and verify the versioned AURA logic dataset.

    python -m aura_logic.datasets.build --out data/aura-logic-v1 [--seeds 24 --variants 3]

Writes one JSONL per family plus ``MANIFEST.json`` (counts and SHA-256 per file, generator source
hash). The build **fails** if any item does not re-verify against the formal engines.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
from pathlib import Path

from . import generators as G


def build(out: Path, seeds: int, variants: int) -> dict:
    items = G.build(seeds=seeds, variants=variants)
    bad = []
    for it in items:
        ok, why = G.verify_item(it)
        if not ok:
            bad.append((it["id"], why))
    if bad:
        raise SystemExit("dataset does not verify:\n" + "\n".join(f"  {i}: {w}" for i, w in bad[:20]))
    out.mkdir(parents=True, exist_ok=True)
    by_family = collections.defaultdict(list)
    for it in items:
        by_family[it["family"]].append(it)
    files = {}
    for fam, rows in by_family.items():
        path = out / f"{fam}.jsonl"
        text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        path.write_text(text, encoding="utf-8")
        files[path.name] = {"items": len(rows), "sha256": hashlib.sha256(text.encode()).hexdigest()}
    labels = collections.Counter((r["category"], r["target"]) for r in items if r["variant"] == 0
                                 and r["answer_format"] not in ("plan", "proof", "number", "set", "choice_set"))
    manifest = {
        "dataset": G.DATASET, "seeds": seeds, "variants": variants, "items": len(items),
        "categories": sorted(G.CATEGORIES), "files": files,
        "generator_sha256": hashlib.sha256(Path(G.__file__).read_bytes()).hexdigest(),
        "label_distribution": {f"{c}|{t}": n for (c, t), n in sorted(labels.items())},
        "verified": True,
    }
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/aura-logic-v1")
    ap.add_argument("--seeds", type=int, default=24)
    ap.add_argument("--variants", type=int, default=3)
    a = ap.parse_args()
    m = build(Path(a.out), a.seeds, a.variants)
    print(json.dumps({k: m[k] for k in ("dataset", "items", "verified")}), file=sys.stdout)
