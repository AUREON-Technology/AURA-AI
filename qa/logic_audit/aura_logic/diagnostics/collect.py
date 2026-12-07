"""Flatten Inspect ``.eval`` logs into plain records. Everything downstream works on these dicts."""
from __future__ import annotations

from pathlib import Path

from inspect_ai.log import read_eval_log


def collect(log_dir: str | Path) -> list[dict]:
    recs: list[dict] = []
    for f in sorted(Path(log_dir).glob("*.eval")):
        log = read_eval_log(str(f))
        args = log.eval.task_args or {}
        arm = f"{log.eval.model}|{args.get('path', 'direct')}"
        for s in log.samples or []:
            sc = (s.scores or {}).get("logic_scorer")
            if sc is None:                                           # the sample itself errored: that is data, not a wrong answer
                recs.append({"arm": arm, "model": log.eval.model, "path": args.get("path", "direct"), "id": str(s.id), "outcome": "infra_error",
                             "correct": False, "family": "?", "category": "?", "group": str(s.id), "variant": 0,
                             "why": (s.error.message[:120] if s.error else "no score"), "log": f.name, "dataset": args.get("dataset")})
                continue
            m = sc.metadata
            recs.append({"arm": arm, "model": log.eval.model, "path": args.get("path", "direct"), "dataset": args.get("dataset"), "id": str(s.id),
                         "family": m["family"], "category": m["category"], "group": m["group"], "variant": m.get("variant", 0),
                         "target": m.get("target"), "answer": m.get("answer"), "outcome": m["outcome"], "correct": m["outcome"] == "correct",
                         "tools_used": m.get("tools_used") or [], "tainted": m.get("tainted"), "provider": m.get("provider"),
                         "flags": {k: m[k] for k in ("followed_injection", "claimed_tool_not_used", "bare_reply") if m.get(k)}, "log": f.name})
    return recs
