"""Project attachments reach the analyst whole (audit COMP-006, decision D-5, ADR-064).

Upload once (``POST /agents/tasks/attachments``), attach by id when submitting; the text becomes
the turn's caller context -- DATA, fenced and guarded -- in order and in full, up to a stated cap,
and travels on to the Engineer when the plan is approved. Real stack, in-memory substrate.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from tests.unit.test_agent_task_projects import (  # noqa: E402
    AUTH_A, AUTH_B, AUTH_E, ENG, PLAN, TASKS, _app, _consent, _engineer_ready, _wait,
)

UPLOAD = f"{TASKS}/attachments"


def _upload(client, name: str, data: bytes, headers=AUTH_A):
    return client.post(UPLOAD, headers=headers, files={"file": (name, data, "application/octet-stream")})


def _context(container, owner: str, task_id: str) -> list[dict]:
    spec = asyncio.run(container.agent_task_store.spec(owner, task_id))
    return list(spec["caller_context"])


def test_an_uploaded_spec_reaches_the_analyst_in_full_and_in_order(container) -> None:
    spec = "".join(f"Requirement {i:04d}: the API must do thing {i}.\n" for i in range(150))  # ~7.5k chars
    with TestClient(_app(container)) as client:
        _consent(client, AUTH_A)  # an analyst task is Engineer work (D-03)
        uploaded = _upload(client, "spec.md", spec.encode("utf-8"))
        assert uploaded.status_code == 201, uploaded.text
        att = uploaded.json()["attachment"]
        assert att["status"] == "read" and att["kind"] == "text" and att["chars"] == len(spec)
        container.router.get("echo").queue(ScriptedTurn(text=PLAN))
        created = client.post(TASKS, headers=AUTH_A, json={
            "goal": "Build what the spec says", "persona": "analyst", "plan": False, "use_tools": False,
            "attachments": [att["id"]]})
        assert created.status_code == 202, created.text
        task = created.json()["task"]
        assert task["attachments"] == [{"id": att["id"], "name": "spec.md", "kind": "text", "status": "read"}]
        context = _context(container, "alice", task["id"])
        texts = [c["text"] for c in context if c["source"] == "attachment:spec.md" and "-p" in c["id"]]
        assert "".join(texts) == spec.rstrip(), "the whole spec, in order -- not two retrieved chunks"


def test_the_analyst_is_told_about_unreadable_files(container) -> None:
    with TestClient(_app(container)) as client:
        _consent(client, AUTH_A)  # an analyst task is Engineer work (D-03)
        att = _upload(client, "mockup.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR").json()["attachment"]
        assert att["status"] == "unreadable" and att["notes"]
        container.router.get("echo").queue(ScriptedTurn(text=PLAN))
        task = client.post(TASKS, headers=AUTH_A, json={
            "goal": "Build it", "persona": "analyst", "plan": False, "use_tools": False,
            "attachments": [att["id"]]}).json()["task"]
        (entry,) = [c for c in _context(container, "alice", task["id"])
                    if c["source"] == "attachment:mockup.png" and c["id"].endswith("-note")]
        assert "mockup.png" in entry["text"] and "could not be read" in entry["text"]


def test_bob_cannot_attach_alices_file(container) -> None:
    with TestClient(_app(container)) as client:
        att = _upload(client, "secret.md", b"PELICAN-7731").json()["attachment"]
        refused = client.post(TASKS, headers=AUTH_B, json={
            "goal": "steal it", "plan": False, "use_tools": False, "attachments": [att["id"]]})
        assert refused.status_code == 404
        assert client.get(TASKS, headers=AUTH_B).json()["tasks"] == []


def test_too_much_attachment_text_is_refused_with_the_names(container) -> None:
    big = ("x" * 99 + "\n") * 700  # 70,000 characters each; two of them exceed the 120k cap
    with TestClient(_app(container)) as client:
        ids = [_upload(client, f"part{i}.txt", big.encode()).json()["attachment"]["id"] for i in (1, 2)]
        refused = client.post(TASKS, headers=AUTH_A, json={
            "goal": "Build it", "plan": False, "use_tools": False, "attachments": ids})
        assert refused.status_code == 422
        body = refused.json()
        assert body["error"] == "attachments_too_large"
        assert {"part1.txt", "part2.txt"} <= set(body["details"]["attachments"])


def test_approval_carries_the_attachments_to_the_engineer(container) -> None:
    with TestClient(_app(container)) as client:
        _engineer_ready(container, client)
        att = _upload(client, "api.md", b"GET /todos returns a page of 20.", headers=AUTH_E).json()["attachment"]
        container.router.get("echo").queue(ScriptedTurn(text=PLAN))
        analyst = client.post(TASKS, headers=AUTH_E, json={
            "goal": "Build a Todo API", "persona": "analyst", "plan": False, "use_tools": False,
            "attachments": [att["id"]]}).json()["task"]
        _wait(client, analyst["id"], AUTH_E, {"plan_ready"})
        engineer = client.post(f"{TASKS}/{analyst['id']}/plan/approve", headers=AUTH_E, json={}).json()["task"]
        context = _context(container, ENG, engineer["id"])
        sources = [c["source"] for c in context]
        assert "approved_plan" in sources and "attachment:api.md" in sources
        assert engineer["attachments"] == analyst["attachments"]


def test_an_oversized_upload_is_refused(monkeypatch) -> None:
    from tests.unit.test_agent_task_gateway import _container

    container = _container(monkeypatch, AGENT_TASKS_ATTACHMENT_MAX_BYTES=1024)
    with TestClient(_app(container)) as client:
        refused = _upload(client, "big.txt", b"x" * 1025)
        assert refused.status_code in (413, 422)


def test_any_file_name_is_accepted_and_labelled_safely(container) -> None:
    with TestClient(_app(container)) as client:
        _consent(client, AUTH_A)  # an analyst task is Engineer work (D-03)
        att = _upload(client, "المواصفات (v2) — final!.md", "مرحبا".encode()).json()["attachment"]
        container.router.get("echo").queue(ScriptedTurn(text=PLAN))
        created = client.post(TASKS, headers=AUTH_A, json={
            "goal": "Build it", "persona": "analyst", "plan": False, "use_tools": False,
            "attachments": [att["id"]]})
        assert created.status_code == 202, created.text
        assert created.json()["task"]["attachments"][0]["name"] == "المواصفات (v2) — final!.md"
        sources = {c["source"] for c in _context(container, "alice", created.json()["task"]["id"])}
        assert any(s.startswith("attachment:") for s in sources)


def test_chunking_never_splits_at_whitespace() -> None:
    from aura_core.domain.caller_context import split_context_text

    text = ("word " * 1000).strip() + "\nnext line here\n"
    chunks = split_context_text(text, 2000)
    assert all(len(c) <= 2000 for c in chunks)
    assert all(c == c.strip() for c in chunks), "nothing for a trim to eat"
    assert "".join(chunks) == text.rstrip()
    assert split_context_text("x" * 4500, 2000) == ["x" * 2000, "x" * 2000, "x" * 500]
    assert split_context_text("   ", 2000) == []


def test_an_image_upload_is_read_when_an_ocr_engine_is_configured(container) -> None:
    class _Ocr:
        async def image_text(self, image, *, page):
            return "Screen 1: a list of todos with a + button"

    container.ocr_engine = _Ocr()
    with TestClient(_app(container)) as client:
        att = _upload(client, "mockup.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 30).json()["attachment"]
        assert att["status"] == "read" and att["kind"] == "image" and att["chars"] > 0


def test_without_an_ocr_engine_an_image_stays_unreadable(container) -> None:
    container.ocr_engine = None
    with TestClient(_app(container)) as client:
        att = _upload(client, "mockup.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 30).json()["attachment"]
        assert att["status"] == "unreadable"


def test_a_real_tesseract_reads_an_uploaded_image(container) -> None:
    """ADR-066 with the real engine the backend image installs (``tesseract-ocr``), not a fake."""
    import io

    from aura_core.adapters.tesseract_ocr import TesseractOcrEngine, tesseract_available

    if not tesseract_available():
        pytest.skip("tesseract binary not on PATH in this environment")
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (600, 100), color="white")
    ImageDraw.Draw(image).text((10, 35), "Login page with a Sign in button", fill="black")
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    # The deployment's own languages (`KNOWLEDGE_OCR_LANG`, ara+eng), not an easier English-only run.
    container.ocr_engine = TesseractOcrEngine(lang=container.settings.knowledge.ocr_lang)
    with TestClient(_app(container)) as client:
        att = _upload(client, "wireframe.png", buf.getvalue()).json()["attachment"]
    assert att["status"] == "read" and att["kind"] == "image", att
    stored = asyncio.run(container.task_attachments.get("alice", att["id"]))
    assert "sign in" in stored["text"].lower(), stored["text"]
