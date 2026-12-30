"""Every push payload the backend builds, as one checked-in file the client is tested against (KAN-335, WP-UX-02).

The phone's ``routeForPush`` decides which page a tap opens from the payload's ``type`` and
``session_kind``. A hand-written map in the client test would drift from what the notifier really
sends, so the contract is generated here by driving the real ``PushNotifier`` with a recording sender:

* here: the file equals what the notifier builds, so a payload change fails this test until the file is
  regenerated;
* the client test (``aura_client``) feeds each entry through ``routeForPush`` and asserts its route.

Regenerate after a deliberate payload change with::

    python -m tests.unit.test_push_payload_contract > ../aura_client/test/fixtures/push_payloads.json
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from aura_core.adapters.push_memory import InMemoryPushDeviceStore, RecordingPushSender
from aura_core.domain.notifications import NotificationKind
from aura_core.domain.push import PushDevice
from aura_core.push import SESSION_KINDS, PushNotifier

_FIXTURE = Path(__file__).resolve().parents[3] / "aura_client" / "test" / "fixtures" / "push_payloads.json"
_USER = "alice"


async def _build() -> dict:
    sender = RecordingPushSender()
    store = InMemoryPushDeviceStore()
    await store.upsert(PushDevice(_USER, "phone", "tok", "android", datetime(2026, 12, 16, tzinfo=timezone.utc)))
    ticks = iter(range(10_000, 10**6, 100))  # every push is past the per-user rate limit
    notifier = PushNotifier(store, sender, clock=lambda: float(next(ticks)))
    sessions = {"s-local": ("local", ""), "s-ide": ("ide", "link-1"), "s-cloud": ("cloud", "")}

    async def resolver(user_id: str, session_id: str) -> tuple[str, str]:
        return sessions[session_id]

    resolving = PushNotifier(store, sender, clock=lambda: float(next(ticks)), session_resolver=resolver)

    plan = [
        ("approval_needed_local", lambda: resolving.notify_approval_needed(_USER, turn_id="t-1", session_id="s-local")),
        ("approval_needed_ide", lambda: resolving.notify_approval_needed(_USER, turn_id="t-2", session_id="s-ide")),
        ("approval_needed_cloud", lambda: resolving.notify_approval_needed(_USER, turn_id="t-3", session_id="s-cloud")),
        ("approval_needed_task", lambda: notifier.notify_approval_needed(
            _USER, turn_id="t-4", session_id="s-local", task_id="task-1")),
        ("approval_needed_agent_run", lambda: notifier.notify_approval_needed(
            _USER, turn_id="t-5", session_kind="agent_run", run_id="run-1", agent_id="agent-1")),
        ("plan_ready", lambda: notifier.notify_task_update(_USER, kind="plan_ready", task_id="task-1")),
        ("task_finished", lambda: notifier.notify_task_update(_USER, kind="task_finished", task_id="task-1")),
        ("chat_reply", lambda: notifier.notify_chat_reply(_USER, session_id="s-ide", link_id="link-1")),
        ("session_finished", lambda: notifier.notify_session_event(
            _USER, kind=NotificationKind.SESSION_FINISHED, session_id="s-ide", link_id="link-1")),
        ("session_failed", lambda: notifier.notify_session_event(
            _USER, kind=NotificationKind.SESSION_FAILED, session_id="s-ide", link_id="link-1")),
        ("session_finished_cloud", lambda: notifier.notify_session_event(
            _USER, kind=NotificationKind.SESSION_FINISHED, session_id="s-cloud", session_kind="cloud")),
        ("session_failed_cloud", lambda: notifier.notify_session_event(
            _USER, kind=NotificationKind.SESSION_FAILED, session_id="s-cloud", session_kind="cloud")),
        ("agent_paused", lambda: notifier.notify_agent_paused(_USER, agent_id="agent-1")),
        ("task_reminder", lambda: notifier.notify_task_reminder(_USER, task_id="todo-1")),
    ]
    payloads = {}
    for name, send in plan:
        before = len(sender.sent)
        assert await send() == 1, f"{name} was not delivered"
        assert len(sender.sent) == before + 1
        payloads[name] = dict(sender.sent[-1][1].data)
    assert await notifier.send_test(_USER, "phone") == "sent"
    payloads["test"] = dict(sender.sent[-1][1].data)
    return {"session_kinds": list(SESSION_KINDS), "payloads": payloads}


def build_contract() -> dict:
    return asyncio.run(_build())


def test_the_checked_in_contract_matches_what_the_notifier_builds() -> None:
    assert _FIXTURE.exists(), f"missing {_FIXTURE}"
    expected = build_contract()
    assert json.loads(_FIXTURE.read_text(encoding="utf-8")) == expected, (
        "the push payload contract the client is tested against no longer matches the notifier; "
        "regenerate it (see this module's docstring) and fix routeForPush if a route moved:\n"
        + json.dumps(expected, indent=2, sort_keys=True)
    )


def test_every_approval_payload_names_a_known_session_kind() -> None:
    contract = build_contract()
    for name, data in contract["payloads"].items():
        if data["type"] == "approval_needed":
            assert data["session_kind"] in SESSION_KINDS, name


def test_the_kinds_open_the_right_page() -> None:
    payloads = build_contract()["payloads"]
    assert payloads["approval_needed_local"]["session_kind"] == "local"
    assert payloads["approval_needed_ide"]["session_kind"] == "ide" and payloads["approval_needed_ide"]["link_id"] == "link-1"
    assert payloads["approval_needed_cloud"]["session_kind"] == "cloud"
    assert payloads["approval_needed_agent_run"]["run_id"] == "run-1"
    assert payloads["agent_paused"] == {"type": "agent_paused", "agent_id": "agent-1"}


class TestContainerResolver:
    """The real wiring: the container tells a cloud session, a phone-linked IDE session and a plain chat apart."""

    async def test_it_tells_the_three_kinds_apart_and_scopes_by_owner(self) -> None:
        from aura_core.config.settings import load_settings
        from aura_core.container import Container
        from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload
        from aura_core.domain.remote import RemoteSession

        container = Container(load_settings(refresh=True, validate=False))
        at = datetime(2026, 12, 16, tzinfo=timezone.utc)
        await container.cloud_sessions.create_or_get(CloudSession(
            session_id="cs-1", owner_id=_USER, repo="acme/api", status="running", created_at=at,
            updated_at=at, last_activity_at=at, payload=CloudSessionPayload(title="t").validated(),
        ))
        await container.remote_control.upsert_session(RemoteSession(
            owner_id=_USER, link_id="link-9", session_id="ide-1", project_id="p", title="t",
            status="running", created_at=at, updated_at=at,
        ))
        resolve = container._push_session_kind
        assert await resolve(_USER, "cs-1") == ("cloud", "")
        assert await resolve(_USER, "ide-1") == ("ide", "link-9")
        assert await resolve(_USER, "plain-chat") == ("local", "")
        assert await resolve("bob", "cs-1") == ("local", ""), "another person's session id is not theirs"
        assert await resolve("bob", "ide-1") == ("local", "")


if __name__ == "__main__":
    print(json.dumps(build_contract(), indent=2, sort_keys=True))
