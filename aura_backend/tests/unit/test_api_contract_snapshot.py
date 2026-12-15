"""The v3 HTTP contract, as reviewed text (architecture evaluation 2026-12-10, R8).

``docs/schemas/api-v3-operations.txt`` lists every operation ``build_app`` serves, one line each:
method, path, query parameters, request body and success response (``aura_core/api/contract.py``).
A change to any of them fails this test until the file is regenerated, so the contract change
lands in the same diff a reviewer reads, beside the code that caused it. Clients hand-write these
shapes (Flutter, console, desktop daemon), so that diff is their only warning.

Regenerate with::

    AURA_UPDATE_API_CONTRACT=1 pytest tests/unit/test_api_contract_snapshot.py

The second test is a ratchet on untyped success responses (routes returning a bare ``JSONResponse``
dict). Their number may only fall. Giving a route a response model is how it falls.

Scope: the operations ``build_app`` registers under the suite's default configuration. Routes the
legacy tree mounts in ``aura_service.py`` (auth, sync, ``api/v2``) and routes behind a flag that is
off in that configuration are not listed.
"""

from __future__ import annotations

import difflib
import os
from pathlib import Path

import pytest

from aura_core.api.contract import contract_lines, untyped_operations

SNAPSHOT = Path(__file__).resolve().parents[3] / "docs" / "schemas" / "api-v3-operations.txt"

#: Operations whose success response declares no schema, as of this file. Lower it when you type
#: a route; never raise it.
UNTYPED_CEILING = 185

_HEADER = (
    "# The v3 HTTP contract, one line per operation: method, path, query parameters, request body,\n"
    "# success response. Generated; do not edit by hand. Regenerate with\n"
    "#   AURA_UPDATE_API_CONTRACT=1 pytest tests/unit/test_api_contract_snapshot.py\n"
    "# from aura_backend/. `untyped` marks a response with no schema (a bare JSONResponse dict).\n"
)


@pytest.fixture
def spec(container) -> dict:
    from aura_core.api import build_app

    async def authenticator(request):  # never called: building the schema runs no request
        return None

    return build_app(container, authenticator=authenticator).openapi()


def test_the_contract_matches_the_committed_snapshot(spec) -> None:
    current = _HEADER + "\n".join(contract_lines(spec)) + "\n"
    if os.environ.get("AURA_UPDATE_API_CONTRACT") == "1":
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(current, encoding="utf-8", newline="\n")
        pytest.skip(f"rewrote {SNAPSHOT.name}")
    committed = SNAPSHOT.read_text(encoding="utf-8") if SNAPSHOT.exists() else ""
    if current != committed:
        diff = "".join(difflib.unified_diff(
            committed.splitlines(keepends=True), current.splitlines(keepends=True),
            fromfile="committed", tofile="current", n=0,
        ))
        pytest.fail(
            "the v3 HTTP contract changed. If that is intended, regenerate the snapshot so the change "
            "is reviewed with the code:\n  AURA_UPDATE_API_CONTRACT=1 pytest "
            "tests/unit/test_api_contract_snapshot.py\n\n" + diff[:6000],
            pytrace=False,
        )


def test_untyped_responses_only_go_down(spec) -> None:
    untyped = untyped_operations(spec)
    assert len(untyped) <= UNTYPED_CEILING, (
        f"{len(untyped)} operations now return an untyped success response (ceiling "
        f"{UNTYPED_CEILING}). Give the new route a response_model instead of a bare JSONResponse dict."
    )
    assert len(untyped) == UNTYPED_CEILING, (
        f"only {len(untyped)} untyped operations remain: lower UNTYPED_CEILING to {len(untyped)}"
    )


def test_the_summary_sees_the_whole_surface(spec) -> None:
    lines = contract_lines(spec)
    assert len(lines) > 250  # a build_app that lost its routers would otherwise pass on nothing
    assert any(line.startswith("POST /api/v3/chat ") for line in lines)
