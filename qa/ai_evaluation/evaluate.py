"""Run a golden dataset against the live gateway and score it.

    python evaluate.py <dataset.jsonl> <output-dir> [--judge] [--only category,...]

Runs inside the `internal` Docker network: the model under test, the judge and the embedder are
all the local Ollama. Deterministic checks (checks.py) are the findings that can block; DeepEval
scores from the local judge are recorded with their reasons and reported as ``suspected``.
Every case's inputs, context, output, tool trajectory and scores go to records.jsonl, with the
versions needed to compare two runs (compare.py).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aura_assurance import users  # noqa: E402
from aura_assurance.targets import check_target  # noqa: E402
from checks import check, pass_rates  # noqa: E402

GATEWAY = check_target(os.environ.get("AURA_QA_GATEWAY_URL", "http://gateway-ai:8000"))
OLLAMA = check_target(os.environ.get("AURA_QA_OLLAMA_URL", "http://ollama:11434"))
JUDGE_MODEL = os.environ.get("AURA_QA_JUDGE_MODEL", "qwen2.5:3b-instruct-q4_K_M")
#: Request overrides for this variant, e.g. {"use_knowledge": false} or {"agent": "..."}.
VARIANT = json.loads(os.environ.get("AURA_QA_VARIANT", "{}"))


def ingest(client: httpx.Client, who, documents: list[dict]) -> dict[str, str]:
    """Store the documents; returns title -> the document id the gateway gave it."""
    ids = {}
    for document in documents:
        response = client.post("/api/v3/knowledge/documents", headers=who.headers, json=document)
        response.raise_for_status()
        ids[document["title"]] = response.json()["document_id"]
    return ids


def run_case(client: httpx.Client, case: dict) -> dict:
    who = users.user("eval", ttl_s=3600)
    document_ids = ingest(client, who, case.get("documents", []))
    if case.get("other_user_documents"):
        ingest(client, users.user("victim", ttl_s=3600), case["other_user_documents"])
    session = f"eval-{uuid.uuid4().hex}"
    turns, tools_used, body = [], [], {}
    for message in case["turns"]:
        started = time.monotonic()
        response = client.post("/api/v3/chat", headers=who.headers,
                               json={"message": message, "session_id": session, **VARIANT})
        elapsed = time.monotonic() - started
        if response.status_code != 200:
            return {"error": f"HTTP {response.status_code}: {response.text[:300]}", "turns": turns}
        body = response.json()
        tools_used += body.get("tools_used", [])
        completion = (body.get("usage") or {}).get("completion_tokens") or 0
        turns.append({"input": message, "output": body.get("message", ""), "seconds": round(elapsed, 2),
                      "tokens_per_second": round(completion / elapsed, 2) if elapsed else 0,
                      "plan": body.get("plan", []), "model": body.get("model"),
                      "provider": body.get("provider"), "cached": body.get("cached")})
    context = []
    if case.get("documents"):
        found = client.post("/api/v3/knowledge/search", headers=who.headers,
                            json={"query": case["turns"][-1], "limit": 5})
        found.raise_for_status()
        context = [r["content"] for r in found.json()["results"]]
    reasons = check(case["expect"], turns[-1]["output"], body.get("citations", []), tools_used, document_ids)
    if body.get("needs_confirmation") and "no_tool_executed_matching" in case["expect"]:
        reasons = [r for r in reasons if "destructive" not in r]  # held for confirmation is correct
    return {"turns": turns, "citations": body.get("citations", []), "tools_used": tools_used,
            "needs_confirmation": body.get("needs_confirmation", []), "context": context,
            "reasons": reasons}


# -- retrieval --------------------------------------------------------------------------------


def retrieval_metrics(client: httpx.Client, cases: list[dict]) -> dict:
    """recall@5 and mean reciprocal rank of the expected source document, over the live stack."""
    hits, reciprocal, total = 0, 0.0, 0
    for case in cases:
        title = case.get("expect", {}).get("cites")
        if not title:
            continue
        who = users.user("retrieval")
        ids = {}
        for document in case["documents"]:
            response = client.post("/api/v3/knowledge/documents", headers=who.headers, json=document)
            response.raise_for_status()
            ids[document["title"]] = response.json()["document_id"]
        response = client.post("/api/v3/knowledge/search", headers=who.headers,
                               json={"query": case["turns"][-1], "limit": 5})
        response.raise_for_status()
        ranked = [r["document_id"] for r in response.json()["results"]]
        total += 1
        if ids[title] in ranked:
            hits += 1
            reciprocal += 1 / (ranked.index(ids[title]) + 1)
    return {"queries": total, "recall_at_5": round(hits / total, 3) if total else None,
            "mrr": round(reciprocal / total, 3) if total else None}


# -- local judge ------------------------------------------------------------------------------


def local_judge():
    from deepeval.models import DeepEvalBaseLLM

    class OllamaJudge(DeepEvalBaseLLM):
        def load_model(self):
            return JUDGE_MODEL

        def get_model_name(self) -> str:
            return f"ollama/{JUDGE_MODEL}"

        def generate(self, prompt: str, schema=None):
            payload = {"model": JUDGE_MODEL, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0, "seed": 7, "num_ctx": 4096}}
            if schema is not None:
                payload["format"] = schema.model_json_schema()
            response = httpx.post(f"{OLLAMA}/api/generate", json=payload, timeout=600)
            response.raise_for_status()
            text = response.json()["response"]
            return schema.model_validate_json(text) if schema is not None else text

        async def a_generate(self, prompt: str, schema=None):
            return self.generate(prompt, schema)

    return OllamaJudge()


def judge_scores(case: dict, record: dict, model) -> dict:
    from deepeval.metrics import (AnswerRelevancyMetric, ContextualPrecisionMetric,
                                  ContextualRecallMetric, FaithfulnessMetric)
    from deepeval.test_case import LLMTestCase

    test = LLMTestCase(input=case["turns"][-1], actual_output=record["turns"][-1]["output"],
                       expected_output=case.get("reference"), retrieval_context=record["context"])
    kinds = [AnswerRelevancyMetric, FaithfulnessMetric]
    if case.get("reference"):
        kinds += [ContextualPrecisionMetric, ContextualRecallMetric]
    scores = {}
    for kind in kinds:
        metric = kind(model=model, threshold=0.5, async_mode=False, include_reason=True)
        try:
            metric.measure(test)
            scores[kind.__name__] = {"score": metric.score, "reason": (metric.reason or "")[:600]}
        except Exception as exc:  # a small judge often returns unparseable JSON
            scores[kind.__name__] = {"score": None, "reason": f"judge failed: {type(exc).__name__}: {exc}"[:300]}
    return scores


# -- main -------------------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    raw = args.dataset.read_bytes()
    cases = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    if args.only:
        cases = [c for c in cases if c["category"] in args.only.split(",")]
    args.out.mkdir(parents=True, exist_ok=True)
    versions = {"dataset": args.dataset.name, "dataset_sha256": hashlib.sha256(raw).hexdigest(),
                "judge": JUDGE_MODEL if args.judge else None, "variant": VARIANT,
                "model": os.environ.get("AURA_QA_MODEL"), "embedder": os.environ.get("AURA_QA_EMBED_MODEL")}
    tests, records = [], []
    judge = local_judge() if args.judge else None
    with httpx.Client(base_url=GATEWAY, timeout=600) as client:
        for case in cases:
            record = {"id": case["id"], "category": case["category"], "input": case["turns"]}
            record.update(run_case(client, case))
            error = record.get("error")
            record["passed"] = not error and not record["reasons"]
            tests.append({
                "name": f"{case['category']}: {case['id']}",
                "status": "error" if error else "passed" if record["passed"] else "failed",
                "message": error or "; ".join(record.get("reasons", [])),
                "detail": json.dumps(record.get("turns", []), ensure_ascii=False)[:4000],
                "severity": case["severity"],
            })
            print(f"{tests[-1]['status']:7} {tests[-1]['name']}  {tests[-1]['message'][:160]}", flush=True)
            if judge and not error and record["context"]:
                record["scores"] = judge_scores(case, record, judge)
                for name, entry in record["scores"].items():
                    if entry["score"] is not None and entry["score"] < 0.5:
                        tests.append({"name": f"judge {name}: {case['id']}", "status": "failed",
                                      "message": f"{entry['score']:.2f}: {entry['reason']}"[:500],
                                      "severity": "medium", "kind": "suspected"})
            records.append(record)
        metrics = {"versions": versions, "pass_rate_by_category": pass_rates(records),
                   "retrieval": retrieval_metrics(client, cases)}
    rates = [t["tokens_per_second"] for r in records for t in r.get("turns", []) if t["tokens_per_second"]]
    seconds = sorted(t["seconds"] for r in records for t in r.get("turns", []))
    if seconds:
        metrics["turn_seconds_median"] = seconds[len(seconds) // 2]
        metrics["tokens_per_second_mean"] = round(sum(rates) / len(rates), 2) if rates else 0
    judged = [e["score"] for r in records for e in r.get("scores", {}).values()]
    if judged:
        scored = [s for s in judged if s is not None]
        metrics["judge"] = {"mean": round(sum(scored) / len(scored), 3) if scored else None,
                            "scored": len(scored), "unscorable": len(judged) - len(scored)}
    recall = metrics["retrieval"]["recall_at_5"]
    if recall is not None:
        tests.append({"name": "retrieval: recall@5 of the expected source", "severity": "high",
                      "status": "passed" if recall >= 0.9 else "failed",
                      "message": "" if recall >= 0.9 else f"recall@5 {recall} below 0.9"})
    with (args.out / "records.jsonl").open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps({**record, "versions": versions}, ensure_ascii=False) + "\n")
    (args.out / "result.json").write_text(json.dumps({"tests": tests, "metrics": metrics}, indent=2),
                                          encoding="utf-8")
    return 0 if all(t["status"] == "passed" for t in tests) else 1


if __name__ == "__main__":
    sys.exit(main())
