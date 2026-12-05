#!/usr/bin/env python3
"""Validate and split the owner's ChatML JSONL. Never edits a row.

    python scripts/prepare_data.py --config configs/ar.yaml --input my_ar_data.jsonl --out runs/ar/data

Writes train.jsonl / validation.jsonl / test.jsonl (rows that passed, byte for byte), report.json
(every issue with its line number, the rows left out and why, token statistics) and exits 1 when any
row had an error, unless --allow-errors (the bad rows are then simply left out of the splits).
The test split is for evaluate.py only; it is never given to training.
"""
import _bootstrap  # noqa: F401  (sets sys.path)

import argparse
import hashlib
import json
import sys
from pathlib import Path

from aura_core.learning.domain_dataset import split_jsonl, validate_jsonl
from kit.config import load_config


def _token_stats(lines, tokenizer_name, revision, max_len):
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(tokenizer_name, revision=revision or None)
    except Exception as exc:  # no network or no transformers: fall back to a character estimate
        return {"method": f"unavailable ({type(exc).__name__}); not measured"}
    lengths = []
    for line in lines:
        msgs = json.loads(line)["messages"]
        text = tok.apply_chat_template(msgs, tokenize=False) if tok.chat_template else \
            "\n".join(m["content"] for m in msgs)
        lengths.append(len(tok(text, add_special_tokens=False)["input_ids"]))
    if not lengths:
        return {"method": "tokenizer", "rows": 0}
    lengths.sort()
    pick = lambda q: lengths[min(len(lengths) - 1, int(q * len(lengths)))]
    return {"method": "tokenizer", "rows": len(lengths), "median": pick(0.5), "p95": pick(0.95),
            "max": lengths[-1], "max_seq_len": max_len,
            "truncation_rate": round(sum(1 for n in lengths if n > max_len) / len(lengths), 4)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--validation", type=float, default=0.05)
    ap.add_argument("--test", type=float, default=0.05)
    ap.add_argument("--allow-errors", action="store_true")
    ap.add_argument("--no-token-stats", action="store_true")
    a = ap.parse_args()

    cfg = load_config(a.config)
    text = Path(a.input).read_text(encoding="utf-8")
    report = validate_jsonl(text, language=cfg.language)
    bad = {i.line for i in report.errors}
    kept = [l for n, l in enumerate(text.splitlines(), start=1) if l.strip() and n not in bad]
    print(f"{report.rows} rows, {len(bad)} with errors, {len(kept)} usable "
          f"({len(report.issues) - len(report.errors)} warnings)")
    for issue in report.issues[:30]:
        print(f"  line {issue.line}: {issue.severity} {issue.code}: {issue.message}")
    if len(report.issues) > 30:
        print(f"  ... {len(report.issues) - 30} more in report.json")
    if bad and not a.allow_errors:
        print("Fix the errors above, or pass --allow-errors to leave those rows out.", file=sys.stderr)
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "report.json").write_text(
            json.dumps(report.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        return 1
    if not kept:
        print("No usable rows.", file=sys.stderr)
        return 1

    parts = split_jsonl("\n".join(kept), seed=int(cfg.train.get("seed", 0)),
                        validation=a.validation, test=a.test)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    digests = {}
    for name, lines in parts.items():
        body = "\n".join(lines) + ("\n" if lines else "")
        (out / f"{name}.jsonl").write_text(body, encoding="utf-8")
        digests[name] = {"rows": len(lines), "sha256": hashlib.sha256(body.encode()).hexdigest()}
        print(f"  {name}: {len(lines)} rows")
    stats = {} if a.no_token_stats else _token_stats(
        parts["train"], cfg.base_model, cfg.base_model_revision, int(cfg.train.get("max_seq_len", 512)))
    if stats.get("truncation_rate", 0) > 0.02:
        print(f"WARNING: {stats['truncation_rate']:.1%} of training rows exceed max_seq_len; their "
              "tails are cut. Raise max_seq_len in the config or shorten those rows.")
    (out / "report.json").write_text(json.dumps({
        **report.as_dict(), "splits": digests, "tokens": stats,
        "left_out_lines": sorted(bad)}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
