"""A persona the task API accepts, for tests of a task's lifecycle that do not care which one.

A task runs as the Engineer, the analyst or one of the caller's own agents (BR-AG-02); a bare
``orchestrator`` is refused. Tests of retry, cancel, idempotency and the like need a task with no
Engineer consent or plan review in the way, so they run it as a custom agent on the orchestrator.
"""

from __future__ import annotations

import uuid
from typing import Any, Mapping


def task_persona(client: Any, headers: Mapping[str, str]) -> str:
    """The id of a custom agent on the orchestrator, made once per client and caller."""
    cache: dict[str, str] = client.__dict__.setdefault("_task_personas", {})
    caller = headers.get("Authorization", "")
    if caller not in cache:
        made = client.post("/api/v3/agents", headers=dict(headers),
                           json={"name": f"Task agent {uuid.uuid4().hex[:8]}", "base_agent": "orchestrator"})
        assert made.status_code == 201, made.text
        cache[caller] = made.json()["id"]
    return cache[caller]
