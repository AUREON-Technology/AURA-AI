"""KAN-234: an upload over its limit is refused with 413 without being held in memory, and a person's
unexpired attachments are metered against a quota that a plan can lower.
"""

from __future__ import annotations

import io

import pytest

from aura_core.api import Principal, build_app
from aura_core.api.uploads import READ_CHUNK_BYTES, read_upload
from aura_core.domain.errors import PayloadTooLargeError
from aura_core.domain.identifiers import UserId

MB = 1024 * 1024


class _CountingFile:
    """An UploadFile stand-in that serves ``size`` bytes and counts exactly how many were handed out,
    which is what "without buffering the full body" is measured by."""

    def __init__(self, size: int, *, declare: bool = False) -> None:
        self._left, self.served, self.reads = size, 0, 0
        self.size = size if declare else None

    async def read(self, n: int = -1) -> bytes:
        self.reads += 1
        n = self._left if n < 0 else min(n, self._left)
        self._left -= n
        self.served += n
        return b"x" * n


class TestReadUpload:
    async def test_a_file_within_the_limit_is_returned_whole(self) -> None:
        assert len(await read_upload(_CountingFile(300_000), 300_000)) == 300_000

    async def test_a_file_over_the_limit_stops_the_read_within_one_chunk_of_it(self) -> None:
        huge = _CountingFile(500 * MB)                       # 500 MiB offered, 1 MiB allowed
        with pytest.raises(PayloadTooLargeError) as caught:
            await read_upload(huge, 1 * MB)
        assert caught.value.http_status == 413 and caught.value.details["limit_bytes"] == 1 * MB
        assert huge.served <= 1 * MB + READ_CHUNK_BYTES, "read past the limit: the body was buffered"
        assert huge.served < 2 * MB, "never anywhere near the 500 MiB offered"

    async def test_a_known_oversized_size_is_refused_before_any_read(self) -> None:
        huge = _CountingFile(500 * MB, declare=True)
        with pytest.raises(PayloadTooLargeError):
            await read_upload(huge, 1 * MB)
        assert huge.reads == 0

    async def test_exactly_the_limit_is_accepted_and_one_byte_more_is_not(self) -> None:
        assert len(await read_upload(_CountingFile(1000), 1000)) == 1000
        with pytest.raises(PayloadTooLargeError):
            await read_upload(_CountingFile(1001), 1000)


def _client(container, user: str = "uploader"):
    from fastapi.testclient import TestClient

    async def authenticate(request):
        return Principal(user_id=UserId(user), email=f"{user}@example.com")

    return TestClient(build_app(container, authenticator=authenticate))


class TestEveryUploadRoute:
    def test_documents_audio_and_attachments_all_answer_413_over_their_limit(self, container, monkeypatch) -> None:
        import aura_core.api.v3 as v3

        monkeypatch.setattr(v3, "MAX_AUDIO_BYTES", 2048)
        object.__setattr__(container.settings.agent_tasks, "attachment_max_bytes", 2048)
        object.__setattr__(container.settings.knowledge, "max_document_bytes", 2048)
        with _client(container) as client:
            document = client.post("/api/v3/knowledge/documents/upload", data={"title": "big"},
                                   files={"file": ("big.txt", b"x" * 5000, "text/plain")})
            audio = client.post("/api/v3/voice/transcribe", files={"file": ("a.wav", b"x" * 5000, "audio/wav")})
            attachment = client.post("/api/v3/agents/tasks/attachments",
                                     files={"file": ("big.txt", b"x" * 5000, "text/plain")})
        for name, response in (("document", document), ("audio", audio), ("attachment", attachment)):
            if name == "audio" and response.status_code == 503:  # no speech engine here: refused before the file is read
                continue
            assert response.status_code == 413, (name, response.status_code, response.text)
            assert response.json()["error"] == "payload_too_large", name
            assert response.json()["details"]["limit_bytes"] == 2048, name

    def test_no_route_reads_an_upload_whole_any_more(self) -> None:
        """The pattern this replaced: ``await file.read()`` with no size, then a length check."""
        import re
        from pathlib import Path

        root = Path(__file__).resolve().parents[2] / "aura_core" / "api"
        offenders = [
            f"{path.name}:{n}" for path in root.glob("*.py") if path.name != "uploads.py"
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"await\s+file\.read\(\s*\)", line)
        ]
        assert not offenders, f"an upload is read whole before its size is checked: {offenders}"


class TestTheMiddlewareAnswers413BeforeTheRouteRuns:
    """The first line of defence is ``PayloadSizeLimitMiddleware``: it counts the bytes that arrive, so a
    chunked body with no Content-Length is stopped too, after the limit rather than after the body."""

    async def test_a_chunked_body_over_the_limit_is_refused_after_the_limit_not_after_the_body(self) -> None:
        from infrastructure.http_limits import PayloadSizeLimitMiddleware

        answered = []
        sent = 0

        async def receive():
            nonlocal sent
            sent += 1
            return {"type": "http.request", "body": b"x" * 400, "more_body": sent < 10_000}

        async def send(message):
            answered.append(message)

        scope = {"type": "http", "method": "POST", "path": "/api/v3/x", "headers": [(b"transfer-encoding", b"chunked")]}

        async def drain_app(scope, receive, send):      # a route that reads its whole body
            while True:
                message = await receive()
                if not message.get("more_body"):
                    break

        middleware = PayloadSizeLimitMiddleware(drain_app, max_bytes=1024)
        await middleware(scope, receive, send)
        assert answered and answered[0]["status"] == 413
        assert sent <= 4, f"the body was consumed to the end ({sent} chunks) before being refused"


class _Plans:
    """A plan whose storage allowance is 1 MiB."""

    class _Plan:
        id, storage_bytes = "free", 1 * MB

    async def metered_workspace(self, caller):
        return "ws-1"

    async def entitlement(self, workspace_id):
        return self._Plan(), None


class TestAttachmentQuota:
    def _upload(self, client, size: int, name: str = "f.txt"):
        return client.post("/api/v3/agents/tasks/attachments", files={"file": (name, b"a" * size, "text/plain")})

    def test_a_person_cannot_stack_up_attachments_past_the_quota(self, container) -> None:
        object.__setattr__(container.settings.agent_tasks, "attachment_user_quota_bytes", 3000)
        with _client(container) as client:
            statuses = [self._upload(client, 1000).status_code for _ in range(4)]
            refused = self._upload(client, 1000)
        assert statuses == [201, 201, 201, 402], statuses
        assert refused.status_code == 402
        body = refused.json()
        assert body["error"] == "plan_limit" and body["details"]["limit"] == "attachment_storage"
        assert body["details"]["used"] == 3000 and body["details"]["allowed"] == 3000

    def test_the_quota_is_per_person(self, container) -> None:
        object.__setattr__(container.settings.agent_tasks, "attachment_user_quota_bytes", 1500)
        with _client(container, "ana") as ana, _client(container, "ben") as ben:
            assert self._upload(ana, 1000).status_code == 201
            assert self._upload(ana, 1000).status_code == 402
            assert self._upload(ben, 1000).status_code == 201

    def test_a_plan_with_less_storage_lowers_the_quota_and_never_raises_it(self, container) -> None:
        container.plans = _Plans()                              # 1 MiB of storage
        object.__setattr__(container.settings.agent_tasks, "attachment_user_quota_bytes", 50 * MB)
        with _client(container) as client:
            ok = self._upload(client, 700_000)
            refused = self._upload(client, 700_000)             # 1.4 MB held would pass 50 MB, not the plan's 1 MiB
        assert ok.status_code == 201 and refused.status_code == 402
        assert refused.json()["details"]["plan"] == "free" and refused.json()["details"]["allowed"] == 1 * MB

    async def test_usage_counts_only_what_has_not_expired(self, container) -> None:
        from aura_core.tasks.attachments import TaskAttachmentStore

        now = [1000.0]
        store = TaskAttachmentStore(container.cache_backend, ttl_s=100, clock=lambda: now[0])
        await store.put("ana", {"bytes": 400})
        now[0] += 60
        await store.put("ana", {"bytes": 600})
        assert await store.usage("ana") == 1000 and await store.usage("ben") == 0
        now[0] += 50                                              # the first has expired, the second has not
        assert await store.usage("ana") == 600
        now[0] += 100
        assert await store.usage("ana") == 0

    def test_a_failing_plan_lookup_falls_back_to_the_deployment_limit(self, container) -> None:
        class Broken:
            async def metered_workspace(self, caller):
                raise RuntimeError("billing store down")

        container.plans = Broken()
        object.__setattr__(container.settings.agent_tasks, "attachment_user_quota_bytes", 1500)
        with _client(container) as client:
            assert self._upload(client, 1000).status_code == 201
            assert self._upload(client, 1000).status_code == 402


class TestTheDecisionIsRecorded:
    def test_the_adr_exists_and_states_the_decision_and_its_triggers(self) -> None:
        from pathlib import Path

        repo = Path(__file__).resolve().parents[3]
        adr = (repo / "docs/architecture/080-object-storage-non-goal.md").read_text(encoding="utf-8")
        for needle in ("non-goal", "C1", "413 payload_too_large", "attachment_storage", "Revisit", "ADR-080"):
            assert needle in adr, needle
        summary = (repo / "docs/module-readiness/storage/design-docs-comparison/2026-11-25/00-executive-summary.md").read_text()
        assert "C1 is resolved" in summary and "080-object-storage-non-goal.md" in summary
