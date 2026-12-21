"""ADR-085 routes answer bad input with a 4xx, never a server error (the api-contract fuzzer's ST901).

The fuzzer sends no body, bodies that are not JSON or not objects, wrong types, NUL bytes, huge numbers and
ids of every shape. Each must come back as a refusal the person can act on (400, 404, 413 or 422), not 5xx.
"""

from __future__ import annotations

import pytest

from tests.security.test_idor import AUTH_A, _app

pytest.importorskip("fastapi")


@pytest.fixture
def client(container):
    from fastapi.testclient import TestClient

    with TestClient(_app(container), raise_server_exceptions=False) as c:
        yield c


def _key(n: int) -> dict[str, str]:
    return {**AUTH_A, "Idempotency-Key": f"perm-input-{n}"}


BAD_BODIES = [
    None, b"", b"not json", b"[1, 2]", b'"text"', b"null", b"123", b"{",
    b'{"mode": 7}', b'{"mode": null}', b'{"mode": "\\u0000"}', b'{"mode": ["ask"]}',
]

BAD_RULES = [
    {}, {"effect": "deny"}, {"effect": 1, "tool": 2, "scope": 3},
    {"effect": "deny", "tool": "command", "pattern": "rm *", "scope": "chat", "session_id": "s\x00x"},
    {"effect": "deny", "tool": "command", "pattern": "rm *", "scope": "chat", "session_id": 5},
    {"effect": "deny", "tool": "command", "pattern": "rm *", "scope": "chat", "session_id": "x" * 5000},
    {"effect": "deny", "tool": "command", "pattern": "a\x00b", "scope": "chat", "session_id": "s1"},
    {"effect": "deny", "tool": "command", "pattern": ["rm"], "scope": "chat", "session_id": "s1"},
    {"effect": "deny", "tool": "command", "pattern": "x" * 5000, "scope": "chat", "session_id": "s1"},
    {"effect": "deny", "tool": "\x00", "scope": "chat", "session_id": "s1"},
    {"effect": "deny", "tool": "x" * 5000, "scope": "chat", "session_id": "s1"},
    {"effect": "deny", "tool": "command", "pattern": "rm *", "scope": "always", "agent": "a\x00b"},
    {"effect": "deny", "tool": "command", "pattern": "rm *", "scope": "always", "agent": {"x": 1}},
    {"effect": "deny", "tool": "command", "pattern": "rm *", "scope": "chat", "session_id": "s\nx"},
]


@pytest.mark.parametrize("body", BAD_BODIES)
def test_default_mode_refuses_bad_bodies(client, body) -> None:
    r = client.put("/api/v3/permissions/default-mode", headers={**_key(hash(body) % 10**9),
                   "Content-Type": "application/json"}, content=body)
    assert 400 <= r.status_code < 500, (body, r.status_code, r.text)


@pytest.mark.parametrize("body", BAD_BODIES)
def test_add_rule_refuses_bad_bodies(client, body) -> None:
    r = client.post("/api/v3/permissions/rules", headers={**_key(hash(body) % 10**9 + 1),
                    "Content-Type": "application/json"}, content=body)
    assert 400 <= r.status_code < 500, (body, r.status_code, r.text)


@pytest.mark.parametrize("i,body", list(enumerate(BAD_RULES)))
def test_add_rule_refuses_bad_fields(client, i, body) -> None:
    r = client.post("/api/v3/permissions/rules", headers=_key(1000 + i), json=body)
    assert 400 <= r.status_code < 500, (body, r.status_code, r.text)


@pytest.mark.parametrize("job_id", ["j0123456789", "x", "j" + "0" * 400, "%00", "..", "j012345678g"])
@pytest.mark.parametrize("offset", ["0", "-1", "99999999999999999999999", "abc", "1.5", "1000000001"])
def test_job_output_refuses_bad_ids_and_offsets(client, job_id, offset) -> None:
    r = client.get(f"/api/v3/engineering/jobs/{job_id}/output", params={"offset": offset}, headers=AUTH_A)
    assert 400 <= r.status_code < 500, (job_id, offset, r.status_code, r.text)
