"""Offline OpenAI-compatible server around a local transformers checkpoint (CPU).

Why it exists: the audit needs a *real* local model behind AURA's real ``openai_compatible`` provider
when Ollama/vLLM are not available. It is a test-bench component, not part of AURA, and is refused
unless it binds loopback and the hub is forced offline. Generation is serialised (one forward loop at a
time) and greedy unless a request sets a temperature.

    HF_HUB_OFFLINE=1 python local_model_server.py --model /path/to/ckpt --name qwen2.5-0.5b --port 8081
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import uuid

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import torch  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer, TextIteratorStreamer  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--name", required=True)
ap.add_argument("--port", type=int, default=8081)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--dtype", default="float32")
ap.add_argument("--threads", type=int, default=2)
args = ap.parse_args()
if args.host not in ("127.0.0.1", "::1", "localhost"):
    raise SystemExit("refusing to bind a non-loopback address")
if os.environ.get("HF_HUB_OFFLINE") != "1":
    raise SystemExit("HF_HUB_OFFLINE must be 1")

torch.set_num_threads(args.threads)
tok = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
model = AutoModelForCausalLM.from_pretrained(args.model, torch_dtype=getattr(torch, args.dtype), local_files_only=True).eval()
LOCK = threading.Lock()
app = FastAPI()


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": args.name, "object": "model", "owned_by": "local"}]}


def _inputs(messages):
    text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return tok(text, return_tensors="pt")


def _gen_kwargs(body, inputs):
    temp = body.get("temperature")
    kw = dict(max_new_tokens=int(body.get("max_tokens") or body.get("max_completion_tokens") or 256),
              pad_token_id=tok.eos_token_id)
    if temp is None or float(temp) <= 0:
        kw["do_sample"] = False
    else:
        kw.update(do_sample=True, temperature=float(temp), top_p=float(body.get("top_p") or 1.0))
    if body.get("seed") is not None:
        torch.manual_seed(int(body["seed"]))
    return kw


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    msgs = [{"role": m["role"], "content": m["content"] if isinstance(m["content"], str) else
             "".join(p.get("text", "") for p in m["content"])} for m in body["messages"]]
    inputs = _inputs(msgs)
    n_in = inputs["input_ids"].shape[1]
    kw = _gen_kwargs(body, inputs)
    cid, created = f"chatcmpl-{uuid.uuid4().hex[:12]}", int(time.time())

    if body.get("stream"):
        streamer = TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)

        def work():
            with LOCK, torch.inference_mode():
                model.generate(**inputs, streamer=streamer, **kw)

        threading.Thread(target=work, daemon=True).start()

        def sse():
            produced = 0
            for piece in streamer:
                produced += 1
                yield "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": created, "model": args.name,
                                             "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}]}) + "\n\n"
            yield "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": created, "model": args.name,
                                         "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": n_in, "completion_tokens": produced, "total_tokens": n_in + produced}}) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(sse(), media_type="text/event-stream")

    with LOCK, torch.inference_mode():
        out = model.generate(**inputs, **kw)
    gen = out[0][n_in:]
    text = tok.decode(gen, skip_special_tokens=True)
    finish = "length" if len(gen) >= kw["max_new_tokens"] else "stop"
    return JSONResponse({"id": cid, "object": "chat.completion", "created": created, "model": args.name,
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": finish}],
                         "usage": {"prompt_tokens": n_in, "completion_tokens": int(len(gen)), "total_tokens": n_in + int(len(gen))}})


if __name__ == "__main__":
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
