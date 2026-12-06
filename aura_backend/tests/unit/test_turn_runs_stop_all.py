"""``POST /agents/stop-all`` also ends server-run turns (ADR-072 WP-02, ADR-041).

The runner's task is registered with ``ActiveTurns`` by the kernel like any other stream, so the kill
switch reaches it with no special case; this pins that with a real kernel and a real slow tool.
"""

from __future__ import annotations

import threading

from tests.unit.test_turn_runs_api import (
    SlowTool, _app, _auth, _body, _run_ids, _until_done, srt, enabled_env,  # noqa: F401 (fixtures)
)
from tests.unit.test_autonomy_profile import ScriptedPlanner


def test_stop_all_ends_detached_runs(srt):
    slow = SlowTool()
    srt.tools.register(slow.build())
    srt.kernel._deps.planner = ScriptedPlanner("slow_tool")
    with _app(srt) as client:
        box: dict = {}
        thread = threading.Thread(
            target=lambda: box.setdefault("res", client.post(
                "/api/v3/chat/stream", headers=_auth("alice"), json=_body(use_tools=True))),
            daemon=True)
        thread.start()
        assert slow.started.wait(10), "the turn never reached its tool"
        run_id = _run_ids(srt)[0]
        assert srt.kernel.active_turns.count("alice") == 1

        stop = client.post("/api/v3/agents/stop-all", headers=_auth("alice"))
        assert stop.status_code == 200 and stop.json()["turns_stopped"] == 1

        thread.join(10)
        assert not thread.is_alive(), "the follower was never answered"
        assert slow.cancelled.is_set()
        frames, status = _until_done(client, run_id)
        assert status == "stopped" and frames[-1]["data"]["error"] == "turn_stopped"
        assert srt.kernel.active_turns.count("alice") == 0
        # Idempotent, and the session is free again.
        again = client.post("/api/v3/agents/stop-all", headers=_auth("alice")).json()
        assert again["turns_stopped"] == 0
