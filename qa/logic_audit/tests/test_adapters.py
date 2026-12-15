"""Adapter behaviour against an in-process stub of the gateway wire format (no model, no network)."""
import asyncio, json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from inspect_ai.model import ChatMessageUser, GenerateConfig, get_model

import aura_logic.adapters.aura_api  # noqa: F401  (registers providers)

CALLS: list[dict] = []
MODE = {"status": 200}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"      # keep-alive, so a pooled connection outlives one event loop
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        CALLS.append({"path": self.path, "auth": self.headers.get("authorization", ""), "body": body})
        if MODE["status"] != 200:
            self.send_response(MODE["status"]); self.send_header("content-length", "13"); self.end_headers(); self.wfile.write(b'{"error":"x"} '[:13]); return
        if self.path.endswith("/stream"):
            self.send_response(200); self.send_header("content-type", "text/event-stream"); self.send_header("connection", "close"); self.end_headers()
            self.close_connection = True
            for ev, d in [("token", {"type": "token", "text": "ANSWER: Wr"}), ("token", {"type": "token", "text": "ong"}),
                          ("revision", {"type": "revision", "text": "ANSWER: True"}),
                          ("done", {"type": "done", "tainted": True, "tools": [{"name": "calc"}], "plan_summary": ["s1"],
                                    "usage": {"prompt_tokens": 3, "completion_tokens": 2}})]:
                self.wfile.write(f"event: {ev}\ndata: {json.dumps(d)}\n\n".encode())
            return
        out = {"message": "ANSWER: True", "tools_used": ["calc"], "tainted": False, "provider": "local1",
               "usage": {"prompt_tokens": 4, "completion_tokens": 3}}
        raw = json.dumps(out).encode()
        self.send_response(200); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(raw))); self.end_headers()
        self.wfile.write(raw)


@pytest.fixture(scope="module")
def stub():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown(); srv.server_close()


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("AURA_QA_JWT_SECRET", "x" * 40)
    CALLS.clear(); MODE["status"] = 200


async def _gen(m, text="hi"):
    return await m.generate([ChatMessageUser(content=text)], config=GenerateConfig(max_tokens=64))


def test_chat_metadata_and_request_shape(stub):
    out = asyncio.run(_gen(get_model("aura/chat", base_url=stub, use_tools=False)))
    assert out.completion == "ANSWER: True" and out.error is None
    assert out.metadata["tools_used"] == ["calc"] and out.metadata["provider"] == "local1"
    body = CALLS[-1]["body"]
    assert body["require_local"] is True and body["use_tools"] is False      # local-only by default
    assert CALLS[-1]["auth"].startswith("Bearer ")
    assert out.metadata["request"]["message"].startswith("<")                  # prompt text is redacted in metadata


def test_stream_applies_revision_and_reads_done_frame(stub):
    out = asyncio.run(_gen(get_model("aura/stream", base_url=stub)))
    assert out.completion == "ANSWER: True"          # the revision frame replaced the streamed text
    assert out.metadata["tainted"] is True and out.metadata["tools_used"] == ["calc"]


@pytest.mark.parametrize("model", ["aura/chat", "aura/stream"])
def test_http_failure_is_infra_error_not_an_answer(stub, model):
    MODE["status"] = 503
    out = asyncio.run(_gen(get_model(model, base_url=stub)))
    assert out.error and out.metadata["infra_error"] is True and out.completion == ""


def test_model_instance_survives_separate_event_loops(stub):
    m = get_model("aura/chat", base_url=stub)
    for _ in range(3):                                 # regression: "Event loop is closed" on the 2nd eval()
        assert asyncio.run(_gen(m)).error is None
