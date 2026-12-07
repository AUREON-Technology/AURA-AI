"""Explicit, opt-in fetch of public benchmark data. The ONLY module that talks to the network for data.

    python -m aura_logic.datasets.fetch [--only NAME ...]

Rules (each enforced in code, not just documented):

* A dataset is fetched only if its Hub card **declares a license**. No declared license -> not fetched,
  recorded as ``skipped`` with the reason.
* Every fetched file is pinned: Hub revision (commit sha) and SHA-256 go into ``data/external/LOCK.json``.
  Evaluation runs verify the lock on load and refuse a file that changed.
* Nothing fetched is committed (``data/external/`` is git-ignored). Redistribution is not our right to grant.
* Evaluation itself runs with the network guard on; this phase is the deliberate exception and is never
  invoked by a profile run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

EXT = Path(__file__).resolve().parents[2] / "data" / "external"
LOCK = EXT / "LOCK.json"

# name -> source. ``patterns`` limit what is downloaded (e.g. skip a 28 MB train split we never use).
SOURCES: dict[str, dict] = {
    "logicbench": {"repo": "cogint/LogicBench-v1.0", "patterns": ["data/LogicBench(Aug)/**/*.json", "README.md"],
                   "note": "propositional / first-order / non-monotonic, yes-no"},
    "folio": {"repo": "tasksource/folio", "patterns": ["folio_v2_*.jsonl", "README.md"],
              "note": "mirror of yale-nlp/FOLIO (canonical card: MIT, gated). Mirror card says only 'cc' "
                      "(variant unspecified): attribution required, research use only, verify before any redistribution."},
    "ruletaker": {"repo": "tasksource/ruletaker", "patterns": ["data/dev-*.parquet", "data/test-*.parquet", "README.md"],
                  "note": "mirror card declares apache-2.0; the original AllenAI release may carry a different license: verify."},
    "acpbench": {"repo": "ibm-research/acp_bench", "patterns": ["acp_*_bool/*.parquet", "acp_*_mcq/*.parquet", "README.md"],
                 "note": "boolean + multiple-choice only. The generative ('gen') split needs the benchmark's own PDDL "
                         "validators, which are not available here, so it is not loaded."},
}
# Located but deliberately not fetched, or not located at all. Reported verbatim in every audit report.
NOT_RUN = {
    "proofwriter": "mirror tasksource/proofwriter declares no license; upstream license could not be verified here",
    "planbench": "mirror tasksource/planbench declares no license; upstream license could not be verified here",
    "logicgame": "not located on the Hugging Face Hub under any searched name",
    "rulearena": "not located on the Hugging Face Hub under any searched name",
    "acpbench_hard": "not located as a separate dataset; ACPBench's generative split needs PDDL validators we do not have",
    "arc_agi_2": "optional; the HF 'arc_agi_v2_public_eval' repo is model outputs, not tasks, and the local model "
                 "available here cannot meaningfully attempt grid puzzles",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(only: list[str] | None = None) -> dict:
    from huggingface_hub import HfApi, snapshot_download
    api, lock = HfApi(), (json.loads(LOCK.read_text()) if LOCK.exists() else {"datasets": {}})
    EXT.mkdir(parents=True, exist_ok=True)
    for name, src in SOURCES.items():
        if only and name not in only:
            continue
        info = api.dataset_info(src["repo"])
        card = info.card_data.to_dict() if info.card_data else {}
        lic = card.get("license")
        if not lic:
            lock["datasets"][name] = {"status": "skipped", "reason": "no license declared on the dataset card", "repo": src["repo"]}
            continue
        dest = EXT / name
        snapshot_download(src["repo"], repo_type="dataset", revision=info.sha, local_dir=dest, allow_patterns=src["patterns"])
        files = {str(p.relative_to(dest)): {"sha256": sha256(p), "bytes": p.stat().st_size}
                 for p in sorted(dest.rglob("*")) if p.is_file() and ".cache" not in p.parts}
        lock["datasets"][name] = {"status": "fetched", "repo": src["repo"], "revision": info.sha, "license": lic,
                                  "note": src["note"], "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "files": files}
    lock["not_run"] = NOT_RUN
    LOCK.write_text(json.dumps(lock, indent=2, sort_keys=True))
    return lock


def verify_lock(name: str) -> Path:
    """Called by every loader: the data on disk must be exactly what was fetched."""
    if not LOCK.exists():
        raise FileNotFoundError(f"{LOCK} missing: run `python -m aura_logic.datasets.fetch` (explicit opt-in)")
    entry = json.loads(LOCK.read_text())["datasets"].get(name)
    if not entry or entry["status"] != "fetched":
        raise FileNotFoundError(f"dataset {name!r} was not fetched ({(entry or {}).get('reason', 'not in lock')})")
    root = EXT / name
    for rel, meta in entry["files"].items():
        p = root / rel
        if not p.exists() or sha256(p) != meta["sha256"]:
            raise RuntimeError(f"{name}/{rel} does not match its pinned SHA-256: refusing to evaluate on altered data")
    return root


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    out = fetch(ap.parse_args().only)
    for n, e in out["datasets"].items():
        print(n, e["status"], e.get("license", e.get("reason")), e.get("revision", "")[:10], f"{len(e.get('files', {}))} files")
