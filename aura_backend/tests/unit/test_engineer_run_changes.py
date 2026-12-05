"""A recorded file change carries its path and counts, and the diff route serves only its owner."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from aura_core.api import Principal, build_app
from aura_core.domain.engineering import EngineerRun, EngineerRunStatus
from aura_core.domain.identifiers import EngineerRunId, UserId

pytest.importorskip("fastapi")


def _client(container, user: str):
    from fastapi.testclient import TestClient

    async def who(request):
        return Principal(user_id=UserId(user), email="u@example.com", role="User", capabilities=())

    return TestClient(build_app(container, authenticator=who))


def _record(container, *, user="alice", path="src/app.py", diff="--- a\n+++ b\n+x\n", added=1, removed=0):
    now = datetime.now(timezone.utc)
    run = EngineerRun(
        id=EngineerRunId.new(), user_id=UserId(user), turn_id="t", correlation_id="c", persona="engineer",
        tool="edit_file", call_id="step_1", status=EngineerRunStatus.SUCCEEDED, created_at=now,
        updated_at=now, path=path, lines_added=added, lines_removed=removed, change_diff=diff,
    )
    asyncio.run(container.engineer_runs.record(run))
    return run.id.value


def test_the_list_carries_path_and_counts(container) -> None:
    run_id = _record(container, added=9, removed=2)
    with _client(container, "alice") as client:
        row = client.get("/api/v3/engineering/runs").json()["runs"][0]
    assert (row["id"], row["path"], row["added"], row["removed"]) == (run_id, "src/app.py", 9, 2)


def test_the_owner_reads_the_diff(container) -> None:
    run_id = _record(container)
    with _client(container, "alice") as client:
        body = client.get(f"/api/v3/engineering/runs/{run_id}/file").json()
    assert body["path"] == "src/app.py" and "+x" in body["diff"] and body["truncated"] is False
    assert (body["added"], body["removed"], body["content"]) == (1, 0, None)


def test_the_list_row_carries_a_diff_cut_to_16_kb_and_the_file_route_the_whole(container) -> None:
    from aura_core.domain.change_summary import CUT_MARKER

    big = "".join(f"+line {i}\n" for i in range(5000))
    run_id = _record(container, diff=big)
    with _client(container, "alice") as client:
        row = client.get("/api/v3/engineering/runs").json()["runs"][0]
        whole = client.get(f"/api/v3/engineering/runs/{run_id}/file").json()
    assert len(row["diff"].encode()) < 16 * 1024 + 200 and row["diff"].endswith(CUT_MARKER)
    assert whole["diff"] == big


def test_another_person_gets_not_found(container) -> None:
    run_id = _record(container)
    with _client(container, "bob") as client:
        assert client.get(f"/api/v3/engineering/runs/{run_id}/file").status_code == 404
        assert client.get("/api/v3/engineering/runs/nope/file").status_code == 404


def test_a_secret_file_is_refused_without_content(container) -> None:
    run_id = _record(container, path=".env", diff="+KEY=hunter2\n")
    with _client(container, "alice") as client:
        response = client.get(f"/api/v3/engineering/runs/{run_id}/file")
    assert response.status_code == 403 and "hunter2" not in response.text


def test_a_cut_diff_says_so(container) -> None:
    from aura_core.domain.change_summary import CUT_MARKER

    run_id = _record(container, diff="+x\n" + CUT_MARKER)
    with _client(container, "alice") as client:
        assert client.get(f"/api/v3/engineering/runs/{run_id}/file").json()["truncated"] is True


def test_the_refusal_names_its_reason_so_the_phone_can_say_why(container) -> None:
    run_id = _record(container, path="keys/server.pem", diff="+PRIVATE\n")
    with _client(container, "alice") as client:
        body = client.get(f"/api/v3/engineering/runs/{run_id}/file").json()
    assert body["details"]["reason"] == "secret_file" and "PRIVATE" not in str(body)
