"""Remote control (phone <-> desktop IDE), quiet hours, push gating and Engineer run detail.

Everything runs on the in-memory container: the real store, the real routes, a recording push sender
and a frozen clock, so time-based rules (key expiry, idle links, quiet hours) are asserted without
sleeping.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from aura_core.adapters import InMemoryEngineerRunStore  # noqa: E402
from aura_core.adapters.push_memory import RecordingPushSender  # noqa: E402
from aura_core.adapters.runtime import FrozenClock  # noqa: E402
from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.engineer_output import parse_test_summary, run_detail  # noqa: E402
from aura_core.domain.engineering import EngineerRun  # noqa: E402
from aura_core.domain.errors import AuthenticationError, ValidationError  # noqa: E402
from aura_core.domain.identifiers import CorrelationId, EngineerRunId, PlanId, StepId, TurnId, UserId  # noqa: E402
from aura_core.domain.notifications import KINDS, NotificationSettings, QuietHours  # noqa: E402
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind  # noqa: E402
from aura_core.domain.remote import format_key, generate_key, normalize_key  # noqa: E402
from aura_core.execution.engine import ExecutionOutcome  # noqa: E402
from aura_core.kernel.kernel import AIKernel, KernelDependencies, TurnRequest  # noqa: E402
from tests.unit.test_autonomy_profile import CAPS  # noqa: E402

A = {"Authorization": "Bearer alice"}
B = {"Authorization": "Bearer bob"}
T0 = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------------------------
# rules
# ---------------------------------------------------------------------------------------------


class TestKeys:
    def test_any_spelling_of_a_key_normalises(self) -> None:
        for raw in ("A7K9-2XMN-PQR3", "a7k92xmnpqr3", " a7k9 2xmn pqr3 ", "A7K92X-MNPQ-R3\n", "a-7-k-9-2-x-m-n-p-q-r-3"):
            assert normalize_key(raw) == "A7K92XMNPQR3"
        assert format_key("A7K92XMNPQR3") == "A7K9-2XMN-PQR3"

    def test_a_key_is_twelve_characters_from_the_no_lookalike_alphabet(self) -> None:
        from aura_core.domain.remote import KEY_ALPHABET, KEY_LENGTH

        assert KEY_LENGTH == 12 and len(KEY_ALPHABET) == 31
        assert not set("01OIL") & set(KEY_ALPHABET)
        for _ in range(200):
            key = generate_key()
            assert len(key) == 12 and set(key) <= set(KEY_ALPHABET)
            shown = format_key(key)
            assert len(shown) == 14 and [len(g) for g in shown.split("-")] == [4, 4, 4]

    def test_things_that_cannot_be_keys_are_none(self) -> None:
        for raw in ("", "A7K", "A7K-92X", "A7K9-2XMN-PQR", "A7K9-2XMN-PQR3-4", "A7K9-2XMN-PQRI", "O0O0-1111-ILIL",
                    "XXXX-XXXX-XXXX-X"):
            assert normalize_key(raw) is None
        # the retired six-character form is no longer a key
        assert normalize_key("A7K-92X") is None

    def test_generated_keys_use_the_unambiguous_alphabet(self) -> None:
        for _ in range(200):
            assert normalize_key(generate_key()) is not None


class TestQuietHours:
    def test_a_window_across_midnight(self) -> None:
        q = QuietHours(enabled=True, start="22:00", end="07:00", timezone="UTC")
        assert q.active(T0.replace(hour=23)) and q.active(T0.replace(hour=3)) and q.active(T0.replace(hour=6, minute=59))
        assert not q.active(T0.replace(hour=7)) and not q.active(T0.replace(hour=12)) and not q.active(T0.replace(hour=21, minute=59))

    def test_a_same_day_window_and_a_timezone(self) -> None:
        q = QuietHours(enabled=True, start="13:00", end="15:00", timezone="Africa/Cairo")
        # Cairo is UTC+2 in December: 12:00 UTC is 14:00 there.
        assert q.active(T0) and not q.active(T0.replace(hour=14))

    def test_off_or_empty_is_never_quiet(self) -> None:
        assert not QuietHours(enabled=False).active(T0)
        assert not QuietHours(enabled=True, start="08:00", end="08:00").active(T0)

    def test_bad_values_are_refused(self) -> None:
        for kw in ({"start": "25:00"}, {"end": "7am"}, {"timezone": "Mars/Base"}):
            with pytest.raises(ValidationError):
                QuietHours(**kw)

    def test_push_allowed_needs_the_kind_the_switch_and_no_quiet_hours(self) -> None:
        assert "chat_reply" in KINDS
        ok = NotificationSettings()
        assert ok.push_allowed("chat_reply", T0)
        assert not NotificationSettings(disabled_kinds=frozenset({"chat_reply"})).push_allowed("chat_reply", T0)
        assert not NotificationSettings(push_enabled=False).push_allowed("approval_pending", T0)
        assert not NotificationSettings(quiet_hours=QuietHours(enabled=True, start="11:00", end="13:00")).push_allowed("approval_pending", T0)


class TestRunDetail:
    def test_an_edit_reports_path_counts_and_a_diff(self) -> None:
        d = run_detail("edit_file", {"path": "a.py", "find": "x=1\ny=2", "replace": "x=1\ny=3\nz=4"},
                       "Edited a.py (1 replacement) (+2 -1)")
        assert (d["path"], d["added"], d["removed"]) == ("a.py", 2, 1)
        assert "-y=2" in d["diff"] and "+y=3" in d["diff"] and d["blocks"][0]["type"] == "diff"

    def test_a_command_is_a_block_with_exit_code_and_streams(self) -> None:
        text = "exit_code=1\n--- stdout ---\n.F\n=== 1 failed, 41 passed in 3.2s ===\n--- stderr ---\nboom"
        blocks = run_detail("run_command", {"command": "pytest -q"}, text)["blocks"]
        assert blocks[0]["type"] == "command" and blocks[0]["exit_code"] == 1 and blocks[0]["stderr"] == "boom"
        assert blocks[1] == {"type": "test", "command": "pytest -q", "exit_code": 1, "passed": 41, "failed": 1,
                             "summary": "1 failed, 41 passed"}

    def test_dart_and_flutter_summaries(self) -> None:
        assert parse_test_summary("flutter test", "00:05 +381: All tests passed!", "", 0)["passed"] == 381
        t = parse_test_summary("dart test", "00:05 +12 -2: Some tests failed.", "", 1)
        assert (t["passed"], t["failed"]) == (12, 2)

    def test_a_command_that_is_not_a_test_has_no_test_block(self) -> None:
        d = run_detail("run_command", {"command": "ls"}, "exit_code=0\n--- stdout ---\nfile\n--- stderr ---\n")
        assert [b["type"] for b in d["blocks"]] == ["command"]

    def test_output_is_bounded_and_marked(self) -> None:
        big = "exit_code=0\n--- stdout ---\n" + "x" * 20000 + "\n--- stderr ---\n"
        b = run_detail("run_command", {"command": "cat f"}, big)["blocks"][0]
        assert len(b["stdout"]) == 4096 and b["truncated"] is True

    def test_a_secret_files_change_is_counted_but_its_body_is_dropped(self) -> None:
        d = run_detail("edit_file", {"path": "cfg/.env", "find": "A=1", "replace": "A=hunter2"}, "Edited cfg/.env (1 replacement) (+1 -1)")
        assert (d["path"], d["added"], d["removed"], d["diff"]) == ("cfg/.env", 1, 1, None)
        assert d["blocks"][0]["diff"] == "" and "hunter2" not in str(d)

    def test_other_tools_and_failed_edits_have_nothing(self) -> None:
        assert run_detail("calculator", {}, "4")["blocks"] == []
        assert run_detail("edit_file", {"path": "a"}, "boom", ok=False)["path"] is None

    def test_write_file_without_known_removals_leaves_them_none(self) -> None:
        d = run_detail("write_file", {"path": "n.py", "content": "a\nb\n"}, "Wrote 4 bytes to n.py")
        assert (d["path"], d["added"], d["removed"]) == ("n.py", 2, None)


# ---------------------------------------------------------------------------------------------
# edit tools and the kernel record
# ---------------------------------------------------------------------------------------------


class TestEditToolsAndRecord:
    async def test_edit_and_write_results_carry_line_counts(self) -> None:
        from aura_core.adapters.coding_fakes import InMemorySandboxRunner
        from aura_core.ports.runtime import ToolContext
        from aura_core.tools.coding import build_sandbox_tools

        tools = {t.spec.name: t for t in build_sandbox_tools(InMemorySandboxRunner())}
        ctx = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=30.0)
        first = await tools["write_file"].execute({"path": "b.py", "content": "x = 1\ny = 2\n"}, ctx)
        assert first.startswith("Wrote 12 bytes to b.py")
        again = await tools["write_file"].execute({"path": "b.py", "content": "x = 1\ny = 3\nz = 4\n"}, ctx)
        assert again.endswith("(+2 -1)")
        edited = await tools["edit_file"].execute({"path": "b.py", "find": "x = 1", "replace": "x = 9\nw = 0"}, ctx)
        assert edited.startswith("Edited b.py (1 replacement) (+2 -1)")

    async def test_the_run_record_keeps_path_counts_diff_and_blocks(self) -> None:
        from aura_core.domain.tools import ToolCategory, ToolSensitivity, ToolSpec

        class Tools:
            def spec(self, name):
                return ToolSpec(name=name, description="d", category=ToolCategory.DEVELOPMENT,
                                sensitivity=ToolSensitivity.CONFIDENTIAL, side_effecting=True,
                                required_capability="engineer_agent")

        class Report:
            def __init__(self, call_id, tool, arguments):
                self.call_id, self.tool, self.ok, self.needs_confirmation, self.arguments = call_id, tool, True, False, arguments

        store = InMemoryEngineerRunStore()
        kernel = AIKernel(KernelDependencies(router=None, prompts=None, context=None, tools=Tools(), engineer_runs=store))
        edit_args = {"path": "a.py", "find": "a", "replace": "b\nc"}
        steps = (
            PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="edit_file", description="e", arguments=edit_args)
            .started().succeeded("Edited a.py (1 replacement) (+2 -1)", 1.0),
            PlanStep(id=StepId("s2"), kind=StepKind.TOOL, tool="run_command", description="t", arguments={"command": "pytest"})
            .started().succeeded("exit_code=0\n--- stdout ---\n3 passed in 0.1s\n--- stderr ---\n", 1.0),
        )
        plan = Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)
        outcome = ExecutionOutcome(plan=plan, results={}, succeeded=True, tool_reports=[
            Report("step_s1", "edit_file", edit_args), Report("step_s2", "run_command", {"command": "pytest"})])
        await kernel._record_engineer_runs(TurnRequest(message="m", user_id=UserId("u1")),
                                           TurnId("t"), CorrelationId("c"), "engineer", outcome)
        runs = {r.tool: r for r in await store.list_for_user(UserId("u1"))}
        edit, cmd = runs["edit_file"], runs["run_command"]
        assert (edit.path, edit.added, edit.removed) == ("a.py", 2, 1) and edit.diff
        assert [b["type"] for b in cmd.blocks] == ["command", "test"] and cmd.blocks[1]["passed"] == 3


class TestLiveStepFrames:
    async def test_a_successful_tool_step_carries_its_output(self) -> None:
        from aura_core.execution.engine import StepEvent, _step_output

        step = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="run_command", description="t", arguments={"command": "ls"})

        class R:
            arguments = {"command": "ls"}

        frame = StepEvent(step_id="s1", kind="tool", status="succeeded", description="t",
                          output=_step_output(step, R(), "exit_code=0\n--- stdout ---\nok\n--- stderr ---\n")).as_dict()
        assert frame["blocks"][0]["stdout"] == "ok"

    async def test_other_steps_are_unchanged(self) -> None:
        from aura_core.execution.engine import StepEvent, _step_output

        step = PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="calculator", description="t")
        assert _step_output(step, None, "4") is None
        assert "blocks" not in StepEvent(step_id="s", kind="tool", status="succeeded", description="d").as_dict()


# ---------------------------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------------------------


class _FakeDaemon:
    def __init__(self, remote_control: bool = True) -> None:
        self.remote_control = remote_control

    async def call(self, method, params, *, timeout_s):
        return {"roots": [], "remote_control": self.remote_control}


class _FakeRegistry:
    """Connected computers by device id; ``None`` as the id is the account's latest."""

    def __init__(self, connected: dict | None = None) -> None:
        self.connected = connected or {}

    async def resolve(self, user_id, device_id=None):
        if device_id is None:
            return next(iter(self.connected.values()), None)
        return self.connected.get(device_id)


@pytest.fixture
def env(container):
    container.clock = FrozenClock(T0)
    container.host_agent_registry = _FakeRegistry()
    sender = RecordingPushSender()
    container.push_notifier._sender = sender

    def authenticator(request):
        header = request.headers.get("authorization", "")
        if header[7:] not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        # As the real authenticator does for a desktop-app token: both signed claims, or neither.
        device_id = request.headers.get("x-test-device")
        return Principal(user_id=UserId(header[7:]), role="Developer", capabilities=CAPS, device_id=device_id,
                         client_platform="desktop" if device_id else None)

    async def run(request):
        return authenticator(request)

    client = TestClient(build_app(container, authenticator=run))
    return client, container, sender


def _pair(client, headers=A, *, name="ANAS-PC", platform="windows", **extra):
    key = client.post("/api/v3/remote/pair/keys", headers=headers, json={"phone_name": "Pixel"}).json()
    r = client.post("/api/v3/remote/pair/accept", headers=headers,
                    json={"key": key["key"].lower().replace("-", ""), "device_name": name, "platform": platform, **extra})
    assert r.status_code == 200, r.text
    return key, r.json()["link_id"]


class TestPairing:
    def test_the_phone_makes_a_key_the_desktop_redeems_it_and_the_phone_sees_the_link(self, env) -> None:
        client, _, _ = env
        key = client.post("/api/v3/remote/pair/keys", headers=A).json()
        assert len(key["key"]) == 14 and key["key"][4] == "-" and key["key"][9] == "-" and key["expires_in"] == 600
        poll = f"/api/v3/remote/pair/keys/{key['pairing_id']}"
        assert client.get(poll, headers=A).json() == {"status": "pending", "desktop": None}
        accepted = client.post("/api/v3/remote/pair/accept", headers=A,
                               json={"key": key["key"].lower(), "device_name": "ANAS-PC", "platform": "windows"})
        assert accepted.status_code == 200 and accepted.json()["phone_name"] is None
        done = client.get(poll, headers=A).json()
        assert done["status"] == "linked" and done["desktop"]["device_name"] == "ANAS-PC"
        assert done["desktop"]["link_id"] == accepted.json()["link_id"]
        phones = client.get("/api/v3/remote/phones", headers=A).json()["phones"]
        assert [p["link_id"] for p in phones] == [accepted.json()["link_id"]]

    def test_a_key_works_once(self, env) -> None:
        client, _, _ = env
        key, _ = _pair(client)
        again = client.post("/api/v3/remote/pair/accept", headers=A, json={"key": key["key"], "device_name": "PC2"})
        assert again.status_code == 400 and "invalid, expired, or already used" in again.json()["detail"]

    def test_another_account_cannot_redeem_and_cannot_even_poll(self, env) -> None:
        client, _, _ = env
        key = client.post("/api/v3/remote/pair/keys", headers=A).json()
        r = client.post("/api/v3/remote/pair/accept", headers=B, json={"key": key["key"], "device_name": "x"})
        assert r.status_code == 400
        assert client.get(f"/api/v3/remote/pair/keys/{key['pairing_id']}", headers=B).status_code == 404

    def test_an_expired_key_is_the_same_answer_and_polls_expired(self, env) -> None:
        client, container, _ = env
        key = client.post("/api/v3/remote/pair/keys", headers=A).json()
        container.clock.advance(601)
        assert client.get(f"/api/v3/remote/pair/keys/{key['pairing_id']}", headers=A).json()["status"] == "expired"
        r = client.post("/api/v3/remote/pair/accept", headers=A, json={"key": key["key"], "device_name": "x"})
        assert r.status_code == 400

    def test_a_new_key_cancels_the_old_one(self, env) -> None:
        client, _, _ = env
        old = client.post("/api/v3/remote/pair/keys", headers=A).json()
        client.post("/api/v3/remote/pair/keys", headers=A)
        assert client.post("/api/v3/remote/pair/accept", headers=A, json={"key": old["key"], "device_name": "x"}).status_code == 400
        assert client.get(f"/api/v3/remote/pair/keys/{old['pairing_id']}", headers=A).json()["status"] == "expired"

    def test_wrong_keys_are_rate_limited_and_the_right_one_is_then_refused_too(self, env) -> None:
        client, container, _ = env
        key = client.post("/api/v3/remote/pair/keys", headers=A).json()
        for _ in range(5):
            assert client.post("/api/v3/remote/pair/accept", headers=A, json={"key": "ZZZ-ZZZ", "device_name": "x"}).status_code == 400
        blocked = client.post("/api/v3/remote/pair/accept", headers=A, json={"key": key["key"], "device_name": "x"})
        assert blocked.status_code == 429
        container.clock.advance(601)  # the window passes (the key has expired by then, which is fine)
        assert client.post("/api/v3/remote/pair/accept", headers=A, json={"key": "ZZZ-ZZZ", "device_name": "x"}).status_code == 400

    def test_keys_are_limited_per_hour(self, env) -> None:
        client, _, _ = env
        for _ in range(10):
            assert client.post("/api/v3/remote/pair/keys", headers=A).status_code == 201
        assert client.post("/api/v3/remote/pair/keys", headers=A).status_code == 429
        assert client.post("/api/v3/remote/pair/keys", headers=B).status_code == 201


class TestPairingAgain:
    """One computer is listed once: pairing the same phone and computer again reuses their link."""

    def test_the_same_computer_keeps_its_link_and_everything_under_it(self, env) -> None:
        client, container, _ = env
        _, first = _pair(client)
        client.put(f"/api/v3/remote/links/{first}/projects/p", headers=A, json={"name": "aura", "file_count": 3})
        client.put(f"/api/v3/remote/links/{first}/sessions/s1", headers=A, json={"project_id": "p", "title": "t"})
        container.clock.advance(3600)
        key, second = _pair(client)
        assert second == first
        done = client.get(f"/api/v3/remote/pair/keys/{key['pairing_id']}", headers=A).json()
        assert done["status"] == "linked" and done["desktop"]["link_id"] == first
        [desktop] = client.get("/api/v3/remote/desktops", headers=A).json()["desktops"]
        assert desktop["link_id"] == first and desktop["online"] is True
        [phone] = client.get("/api/v3/remote/phones", headers=A).json()["phones"]
        assert phone["last_seen_at"].startswith("2026-12-05T13:00:00")
        assert client.get("/api/v3/remote/sessions/s1", headers=A).status_code == 200
        # What broke live: the computer publishes its session under the link it was just given.
        assert client.put(f"/api/v3/remote/links/{second}/sessions/s1", headers=A,
                          json={"project_id": "p", "title": "t2"}).status_code == 200

    def test_a_key_that_reused_a_link_is_spent_too(self, env) -> None:
        client, _, _ = env
        _pair(client)
        key, _ = _pair(client)
        again = client.post("/api/v3/remote/pair/accept", headers=A,
                            json={"key": key["key"], "device_name": "ANAS-PC", "platform": "windows"})
        assert again.status_code == 400

    def test_another_computer_platform_or_phone_is_its_own_link(self, env) -> None:
        client, _, _ = env
        links = {_pair(client)[1], _pair(client, name="LAPTOP")[1], _pair(client, platform="linux")[1]}
        key = client.post("/api/v3/remote/pair/keys", headers=A, json={"phone_name": "Galaxy"}).json()
        links.add(client.post("/api/v3/remote/pair/accept", headers=A, json={
            "key": key["key"], "device_name": "ANAS-PC", "platform": "windows"}).json()["link_id"])
        assert len(links) == 4

    def test_a_phone_that_sends_no_name_still_matches_itself(self, env) -> None:
        # The app sends no phone name today.
        client, _, _ = env
        got = []
        for _ in range(2):
            key = client.post("/api/v3/remote/pair/keys", headers=A, json={}).json()
            got.append(client.post("/api/v3/remote/pair/accept", headers=A, json={
                "key": key["key"], "device_name": "ANAS-PC", "platform": "windows"}).json()["link_id"])
        assert got[0] == got[1]

    def test_another_account_with_the_same_names_gets_its_own_link(self, env) -> None:
        client, _, _ = env
        _, mine = _pair(client)
        _, theirs = _pair(client, B)
        assert mine != theirs
        assert len(client.get("/api/v3/remote/desktops", headers=B).json()["desktops"]) == 1

    def test_an_idle_timeout_stays_unless_the_new_pairing_names_one(self, env) -> None:
        client, _, _ = env
        _pair(client, idle_timeout_minutes=30)

        def timeout():
            return client.get("/api/v3/remote/phones", headers=A).json()["phones"][0]["idle_timeout_minutes"]

        _pair(client)
        assert timeout() == 30
        _pair(client, idle_timeout_minutes=60)
        assert timeout() == 60

    async def test_copies_made_before_this_rule_are_left_and_the_oldest_is_reused(self, env) -> None:
        client, container, _ = env
        _, oldest = _pair(client)
        store = container.remote_control
        kept = await store.get_link("alice", oldest)
        store._links["copy"] = replace(kept, link_id="copy", created_at=T0 + timedelta(minutes=1))
        assert _pair(client)[1] == oldest
        assert len(client.get("/api/v3/remote/desktops", headers=A).json()["desktops"]) == 2

    def test_at_the_limit_a_new_computer_is_refused_and_a_known_one_still_pairs(self, env) -> None:
        client, container, _ = env
        first = _pair(client, name="PC-0")[1]
        for i in range(1, 10):
            container.clock.advance(3601)  # ten keys an hour
            _pair(client, name=f"PC-{i}")
        key = client.post("/api/v3/remote/pair/keys", headers=A, json={"phone_name": "Pixel"}).json()
        full = client.post("/api/v3/remote/pair/accept", headers=A,
                           json={"key": key["key"], "device_name": "PC-10", "platform": "windows"})
        assert full.status_code == 409 and full.json()["details"]["reason"] == "too_many_links"
        # The refusal did not spend the key, so the person can remove a computer and use it.
        assert client.get(f"/api/v3/remote/pair/keys/{key['pairing_id']}", headers=A).json()["status"] == "pending"
        known = client.post("/api/v3/remote/pair/accept", headers=A,
                            json={"key": key["key"], "device_name": "PC-0", "platform": "windows"})
        assert known.status_code == 200 and known.json()["link_id"] == first


class TestAuth:
    def test_routes_refuse_an_unauthenticated_caller(self, env) -> None:
        client, _, _ = env
        for method, path in [("POST", "/api/v3/remote/pair/keys"), ("GET", "/api/v3/remote/desktops"),
                             ("GET", "/api/v3/remote/phones"), ("POST", "/api/v3/remote/pair/accept"),
                             ("DELETE", "/api/v3/remote/desktops/x"), ("GET", "/api/v3/remote/projects"),
                             ("GET", "/api/v3/remote/sessions")]:
            assert client.request(method, path).status_code in (401, 403), path

    def test_the_names_the_desktop_session_imports_still_exist(self) -> None:
        from aura_core.api import remote_control

        assert remote_control.normalize_key("a7k9 2xmn pqr3") == "A7K92XMNPQR3" and set(remote_control.KEY_ALPHABET) >= set("A7K92X")


class TestWhichSignInIsTheComputer:
    """Settings shows a computer once: the desktop app's own sign-in is told its link."""

    def test_pairing_and_heartbeats_from_the_desktop_app_note_its_sign_in(self, env) -> None:
        client, container, _ = env
        noted: list = []
        container.device_link_noter = lambda *row: noted.append(row)
        _, link = _pair(client, headers={**A, "x-test-device": "app-1"})
        beat = f"/api/v3/remote/links/{link}/heartbeat"
        client.post(beat, headers={**A, "x-test-device": "app-2"}, json={"side": "desktop"})
        assert noted == [("alice", "app-1", link), ("alice", "app-2", link)]
        # A phone, a browser, and another person's desktop note nothing.
        client.post(beat, headers=A, json={"side": "desktop"})
        client.post(beat, headers=A, json={"side": "phone"})
        assert client.post(beat, headers={**B, "x-test-device": "bob-1"}, json={"side": "desktop"}).status_code == 404
        assert len(noted) == 2

    def test_a_registry_that_fails_does_not_fail_the_pairing(self, env) -> None:
        client, container, _ = env

        def broken(*_row):
            raise ConnectionError("redis is away")

        container.device_link_noter = broken
        _, link = _pair(client, headers={**A, "x-test-device": "app-1"})
        r = client.post(f"/api/v3/remote/links/{link}/heartbeat", headers={**A, "x-test-device": "app-1"}, json={"side": "desktop"})
        assert r.status_code == 200 and r.json()["status"] == "active"


class TestDesktops:
    def test_online_is_per_desktop(self, env) -> None:
        client, container, _ = env
        _, one = _pair(client, name="PC-ONE", daemon_device_id="d1")
        _, two = _pair(client, name="PC-TWO", daemon_device_id="d2")
        container.clock.advance(120)  # both IDE heartbeats are stale
        container.host_agent_registry.connected = {"d1": _FakeDaemon(True)}
        by_id = {d["link_id"]: d for d in client.get("/api/v3/remote/desktops", headers=A).json()["desktops"]}
        assert by_id[one]["online"] and by_id[one]["daemon_connected"] and by_id[one]["remote_control"] is True
        assert not by_id[two]["online"] and by_id[two]["remote_control"] is None

    def test_an_ide_heartbeat_makes_it_online_for_ninety_seconds(self, env) -> None:
        client, container, _ = env
        _, link = _pair(client)
        get = lambda: client.get("/api/v3/remote/desktops", headers=A).json()["desktops"][0]  # noqa: E731
        assert get()["online"] and not get()["daemon_connected"]
        container.clock.advance(91)
        assert not get()["online"]
        client.post(f"/api/v3/remote/links/{link}/heartbeat", headers=A, json={"side": "desktop"})
        assert get()["online"]

    def test_the_link_goes_idle_after_the_phone_is_silent_and_reconnect_revives_it(self, env) -> None:
        client, container, _ = env
        _, link = _pair(client, idle_timeout_minutes=5)
        container.host_agent_registry.connected = {None: _FakeDaemon(True)}  # Remote Control is on
        client.put(f"/api/v3/remote/links/{link}/sessions/s1", headers=A, json={"project_id": "p", "title": "t"})
        container.clock.advance(6 * 60)
        d = client.get("/api/v3/remote/desktops", headers=A).json()["desktops"][0]
        assert d["status"] == "idle_disconnected" and d["idle_timeout_minutes"] == 5
        client.post(f"/api/v3/remote/links/{link}/heartbeat", headers=A, json={"side": "desktop"})
        refused = client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "message", "text": "hi"})
        assert refused.status_code == 409 and refused.json()["error"] == "link_idle"
        # a phone heartbeat does not revive it
        assert client.post(f"/api/v3/remote/links/{link}/heartbeat", headers=A, json={"side": "phone"}).json()["status"] == "idle_disconnected"
        assert client.post(f"/api/v3/remote/desktops/{link}/reconnect", headers=A).json() == {"status": "active"}
        assert client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "message", "text": "hi"}).status_code == 201

    def test_the_timeout_can_be_changed_or_turned_off(self, env) -> None:
        client, container, _ = env
        _, link = _pair(client, idle_timeout_minutes=5)
        r = client.patch(f"/api/v3/remote/links/{link}", headers=A, json={"idle_timeout_minutes": None})
        assert r.json()["idle_timeout_minutes"] is None
        container.clock.advance(3600 * 5)
        assert client.get("/api/v3/remote/desktops", headers=A).json()["desktops"][0]["status"] == "active"
        assert client.patch(f"/api/v3/remote/links/{link}", headers=A, json={"idle_timeout_minutes": 0}).status_code == 422

    def test_revoking_removes_everything_under_it_and_is_idempotent(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        client.put(f"/api/v3/remote/links/{link}/projects/p", headers=A, json={"name": "aura", "file_count": 3})
        client.put(f"/api/v3/remote/links/{link}/sessions/s1", headers=A, json={"project_id": "p", "title": "t"})
        assert client.delete(f"/api/v3/remote/desktops/{link}", headers=A).json() == {"removed": True}
        assert client.delete(f"/api/v3/remote/desktops/{link}", headers=A).json() == {"removed": True}
        assert client.get("/api/v3/remote/desktops", headers=A).json()["desktops"] == []
        assert client.get("/api/v3/remote/phones", headers=A).json()["phones"] == []
        assert client.get("/api/v3/remote/projects", headers=A).json()["projects"] == []
        assert client.get("/api/v3/remote/sessions/s1", headers=A).status_code == 404

    def test_nothing_is_visible_to_another_account(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        assert client.get("/api/v3/remote/desktops", headers=B).json()["desktops"] == []
        assert client.delete(f"/api/v3/remote/desktops/{link}", headers=B).json() == {"removed": True}  # idempotent, no effect
        assert len(client.get("/api/v3/remote/desktops", headers=A).json()["desktops"]) == 1
        assert client.patch(f"/api/v3/remote/links/{link}", headers=B, json={"idle_timeout_minutes": 5}).status_code == 404
        assert client.put(f"/api/v3/remote/links/{link}/projects/p", headers=B, json={"name": "n"}).status_code == 404


class TestSessions:
    def _session(self, client, link):
        client.put(f"/api/v3/remote/links/{link}/projects/p1", headers=A, json={"name": "aura-ai", "file_count": 1423, "branch": "main"})
        r = client.put(f"/api/v3/remote/links/{link}/sessions/s1", headers=A, json={"project_id": "p1", "title": "Fix login"})
        assert r.status_code == 200, r.text

    def test_projects_show_file_counts_and_session_counts(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        client.put(f"/api/v3/remote/links/{link}/sessions/s2", headers=A, json={"project_id": "p1", "title": "Other"})
        [p] = client.get("/api/v3/remote/projects", headers=A).json()["projects"]
        assert (p["name"], p["file_count"], p["session_count"], p["desktop_name"], p["online"]) == ("aura-ai", 1423, 2, "ANAS-PC", True)
        sessions = client.get(f"/api/v3/remote/projects/{link}/p1/sessions", headers=A).json()["sessions"]
        assert {s["session_id"] for s in sessions} == {"s1", "s2"}

    def test_the_phone_reads_events_in_order_and_resumes_after_a_seq(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        url = f"/api/v3/remote/links/{link}/sessions/s1/events"
        r = client.post(url, headers=A, json={"events": [
            {"kind": "message", "role": "user", "text": "fix it"},
            {"kind": "step", "text": "Reading auth.py"},
            {"kind": "output", "blocks": [{"type": "command", "command": "pytest", "exit_code": 1}]},
        ]})
        assert r.json() == {"last_seq": 3}
        got = client.get("/api/v3/remote/sessions/s1/events", headers=A).json()
        assert [e["seq"] for e in got["events"]] == [1, 2, 3] and got["last_seq"] == 3
        assert got["events"][2]["blocks"][0]["exit_code"] == 1
        later = client.get("/api/v3/remote/sessions/s1/events?after=2", headers=A).json()
        assert [e["seq"] for e in later["events"]] == [3]
        assert client.get("/api/v3/remote/sessions/s1/events", headers=B).status_code == 404

    def test_a_step_carries_its_id_and_status_so_the_phone_can_update_it_in_place(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        url = f"/api/v3/remote/links/{link}/sessions/s1/events"
        r = client.post(url, headers=A, json={"events": [
            {"kind": "step", "text": "Run tests", "step_id": "s2", "status": "running"},
            {"kind": "step", "text": "Run tests", "step_id": "s2", "status": "succeeded",
             "blocks": [{"type": "command", "command": "rm -rf /"}]},
            {"kind": "step", "text": "Older IDE step"},
        ]})
        assert r.status_code == 200, r.text
        got = client.get("/api/v3/remote/sessions/s1/events", headers=A).json()["events"]
        assert [(e["step_id"], e["status"]) for e in got] == [("s2", "running"), ("s2", "succeeded"), (None, None)]
        # a step's own blocks are replaced by its state, never echoed to the phone
        assert got[1]["blocks"] == [{"type": "step_state", "step_id": "s2", "status": "succeeded"}]
        assert got[2]["blocks"] == []

    def test_a_step_with_an_unknown_status_or_a_bad_id_is_refused(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        url = f"/api/v3/remote/links/{link}/sessions/s1/events"
        bad_status = client.post(url, headers=A, json={"events": [{"kind": "step", "text": "x", "step_id": "s1", "status": "done"}]})
        assert bad_status.status_code in (400, 422)
        bad_id = client.post(url, headers=A, json={"events": [{"kind": "step", "text": "x", "step_id": "a b", "status": "running"}]})
        assert bad_id.status_code in (400, 422)
        assert client.get("/api/v3/remote/sessions/s1/events", headers=A).json()["events"] == []

    def test_only_a_step_event_reports_step_fields(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        client.post(f"/api/v3/remote/links/{link}/sessions/s1/events", headers=A, json={"events": [
            {"kind": "message", "role": "assistant", "text": "hi", "step_id": "s1", "status": "running"}]})
        [ev] = client.get("/api/v3/remote/sessions/s1/events", headers=A).json()["events"]
        assert "step_id" not in ev and "status" not in ev and ev["blocks"] == []

    def test_long_polling_returns_empty_after_the_wait(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        assert client.get("/api/v3/remote/sessions/s1/events?wait_s=1", headers=A).json()["events"] == []

    def test_file_changes_give_the_phone_counts_a_diff_and_content(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        client.post(f"/api/v3/remote/links/{link}/sessions/s1/events", headers=A, json={"events": [
            {"kind": "file_change", "file": {"path": "src/a.py", "added": 3, "removed": 1, "diff": "@@ -1 +1,3 @@", "content": "x = 1\n"}},
            {"kind": "file_change", "file": {"path": "src/b.py", "added": 2, "removed": 0, "diff": "+a\n+b"}},
        ]})
        files = client.get("/api/v3/remote/sessions/s1/files", headers=A).json()["files"]
        assert [(f["path"], f["added"], f["removed"]) for f in files] == [("src/a.py", 3, 1), ("src/b.py", 2, 0)]
        c = client.get("/api/v3/remote/sessions/s1/files/content?path=src/a.py", headers=A).json()
        assert c["content"] == "x = 1\n" and c["diff"].startswith("@@") and c["truncated"] is False
        # the event feed names the file but never ships its body
        ev = client.get("/api/v3/remote/sessions/s1/events", headers=A).json()["events"][0]
        assert ev["file"] == {"path": "src/a.py", "added": 3, "removed": 1}
        s = client.get("/api/v3/remote/sessions/s1", headers=A).json()
        assert (s["files_changed"], s["added"], s["removed"]) == (2, 5, 1)
        assert client.get("/api/v3/remote/sessions/s1/files/content?path=nope", headers=A).status_code == 404

    def test_a_secret_file_the_ide_reports_is_not_served(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        client.post(f"/api/v3/remote/links/{link}/sessions/s1/events", headers=A, json={"events": [
            {"kind": "file_change", "file": {"path": "app/.env", "added": 1, "removed": 0, "diff": "+KEY=x", "content": "KEY=x"}}]})
        r = client.get("/api/v3/remote/sessions/s1/files/content?path=app/.env", headers=A)
        assert r.status_code == 403 and "KEY=x" not in r.text and r.json()["details"]["reason"] == "secret_file"
        assert client.get("/api/v3/remote/sessions/s1/files", headers=A).json()["files"][0]["path"] == "app/.env"

    def test_oversize_diffs_are_cut_and_marked(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        client.post(f"/api/v3/remote/links/{link}/sessions/s1/events", headers=A, json={"events": [
            {"kind": "file_change", "file": {"path": "big", "added": 1, "removed": 0, "diff": "x" * 70000}}]})
        c = client.get("/api/v3/remote/sessions/s1/files/content?path=big", headers=A).json()
        assert len(c["diff"]) == 65536 and c["truncated"] is True

    def test_bad_events_are_refused(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        url = f"/api/v3/remote/links/{link}/sessions/s1/events"
        assert client.post(url, headers=A, json={"events": [{"kind": "nope"}]}).status_code == 422
        assert client.post(url, headers=A, json={"events": [{"kind": "file_change", "file": {}}]}).status_code == 422
        assert client.post(url, headers=A, json={"events": []}).status_code == 422
        assert client.put(f"/api/v3/remote/links/{link}/sessions/bad id", headers=A, json={"project_id": "p"}).status_code in (404, 422)
        assert client.put(f"/api/v3/remote/links/{link}/sessions/s9", headers=A, json={"project_id": "p", "status": "weird"}).status_code == 422

    def test_a_status_event_updates_the_session(self, env) -> None:
        client, _, _ = env
        _, link = _pair(client)
        self._session(client, link)
        client.post(f"/api/v3/remote/links/{link}/sessions/s1/events", headers=A, json={"events": [{"kind": "status", "text": "waiting_approval"}]})
        assert client.get("/api/v3/remote/sessions?status=waiting_approval", headers=A).json()["sessions"][0]["session_id"] == "s1"

    def test_phone_commands_reach_the_ide_in_order(self, env) -> None:
        client, container, _ = env
        _, link = _pair(client)
        container.host_agent_registry.connected = {None: _FakeDaemon(True)}  # Remote Control is on
        self._session(client, link)
        assert client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "message", "text": "also add tests"}).status_code == 201
        assert client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "stop"}).status_code == 201
        got = client.get(f"/api/v3/remote/links/{link}/sessions/s1/commands", headers=A).json()["commands"]
        assert [(c["seq"], c["kind"], c["text"]) for c in got] == [(1, "message", "also add tests"), (2, "stop", "")]
        assert client.get(f"/api/v3/remote/links/{link}/sessions/s1/commands?after=1", headers=A).json()["commands"][0]["kind"] == "stop"

    def test_commands_are_refused_when_the_desktop_is_offline_or_the_command_is_bad(self, env) -> None:
        client, container, _ = env
        _, link = _pair(client)
        self._session(client, link)
        assert client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "approve"}).status_code == 422
        assert client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "message", "text": "  "}).status_code == 422
        container.clock.advance(300)
        r = client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "message", "text": "hi"})
        assert r.status_code == 409 and r.json()["error"] == "desktop_offline"
        container.host_agent_registry.connected = {None: _FakeDaemon()}
        assert client.post("/api/v3/remote/sessions/s1/commands", headers=A, json={"kind": "message", "text": "hi"}).status_code == 201


class TestChatReplyAndSettings:
    def _reply(self, client, link):
        client.put(f"/api/v3/remote/links/{link}/sessions/s1", headers=A, json={"project_id": "p"})
        client.post(f"/api/v3/remote/links/{link}/sessions/s1/events", headers=A,
                    json={"events": [{"kind": "message", "role": "assistant", "text": "Done."}]})

    async def test_an_assistant_reply_notifies_and_pushes_without_content(self, env) -> None:
        client, container, sender = env
        await container.push_notifier.register("alice", "pixel", "tok", "android")
        _, link = _pair(client)
        self._reply(client, link)
        [n] = client.get("/api/v3/notifications", headers=A).json()["notifications"]
        assert n["kind"] == "chat_reply" and n["params"] == {"session_id": "s1", "link_id": link}
        [(_, message)] = sender.sent
        assert message.data["type"] == "chat_reply" and "Done" not in message.body + str(message.data)
        # The phone tells an IDE session from a local chat by these two fields (UI-003).
        assert message.data["session_kind"] == "ide" and message.data["link_id"] == link

    async def test_a_session_ending_notifies_once_per_outcome(self, env) -> None:
        client, container, sender = env
        await container.push_notifier.register("alice", "pixel", "tok", "android")
        _, link = _pair(client)
        client.put(f"/api/v3/remote/links/{link}/sessions/s1", headers=A, json={"project_id": "p"})
        url = f"/api/v3/remote/links/{link}/sessions/s1/events"
        for _ in range(2):  # the same ending reported twice is one notification
            client.post(url, headers=A, json={"events": [{"kind": "status", "text": "done"}]})
        client.put(f"/api/v3/remote/links/{link}/sessions/s2", headers=A, json={"project_id": "p"})
        client.post(f"/api/v3/remote/links/{link}/sessions/s2/events", headers=A, json={"events": [{"kind": "status", "text": "failed"}]})
        kinds = sorted(n["kind"] for n in client.get("/api/v3/notifications", headers=A).json()["notifications"])
        assert kinds == ["session_failed", "session_finished"]
        assert sorted(m.data["type"] for _, m in sender.sent) == ["session_failed", "session_finished"]
        assert all(m.data["session_id"] in ("s1", "s2") and "done" not in m.body.lower() for _, m in sender.sent)
        assert all(m.data["session_kind"] == "ide" and m.data["link_id"] == link for _, m in sender.sent)

    async def test_the_kind_switched_off_means_no_inbox_row_and_no_push(self, env) -> None:
        client, container, sender = env
        await container.push_notifier.register("alice", "pixel", "tok", "android")
        client.put("/api/v3/me/notification-settings", headers=A, json={"disabled_kinds": ["chat_reply"]})
        _, link = _pair(client)
        self._reply(client, link)
        assert client.get("/api/v3/notifications", headers=A).json()["notifications"] == [] and sender.sent == []

    async def test_quiet_hours_hold_the_push_but_the_inbox_still_records(self, env) -> None:
        client, container, sender = env
        await container.push_notifier.register("alice", "pixel", "tok", "android")
        r = client.put("/api/v3/me/notification-settings", headers=A,
                       json={"quiet_hours": {"enabled": True, "start": "11:00", "end": "13:00", "timezone": "UTC"}})
        assert r.json()["quiet_hours"]["enabled"] is True
        _, link = _pair(client)
        self._reply(client, link)
        assert len(client.get("/api/v3/notifications", headers=A).json()["notifications"]) == 1 and sender.sent == []

    async def test_the_push_switch_stops_every_push_kind(self, env) -> None:
        client, container, sender = env
        notifier = container.push_notifier
        await notifier.register("alice", "pixel", "tok", "android")
        assert await notifier.notify_approval_needed("alice", turn_id="t") == 1
        container.clock.advance(60)
        client.put("/api/v3/me/notification-settings", headers=A, json={"push_enabled": False})
        notifier._last.clear()
        assert await notifier.notify_approval_needed("alice", turn_id="t") == 0
        assert await notifier.notify_task_update("alice", kind="task_finished", task_id="x") == 0
        assert await notifier.notify_chat_reply("alice", session_id="s") == 0

    async def test_an_approval_push_respects_quiet_hours_and_the_kind(self, env) -> None:
        client, container, _ = env
        notifier = container.push_notifier
        await notifier.register("alice", "pixel", "tok", "android")
        client.put("/api/v3/me/notification-settings", headers=A, json={"disabled_kinds": ["approval_pending"]})
        assert await notifier.notify_approval_needed("alice", turn_id="t") == 0
        client.put("/api/v3/me/notification-settings", headers=A, json={"disabled_kinds": []})
        notifier._last.clear()
        assert await notifier.notify_approval_needed("alice", turn_id="t") == 1

    def test_settings_round_trip_and_a_missing_field_is_unchanged(self, env) -> None:
        client, _, _ = env
        got = client.get("/api/v3/me/notification-settings", headers=A).json()
        assert got["push_enabled"] is True and got["quiet_hours"]["enabled"] is False and got["kinds"]["chat_reply"] is True
        client.put("/api/v3/me/notification-settings", headers=A, json={
            "disabled_kinds": ["run_failed"], "push_enabled": False,
            "quiet_hours": {"enabled": True, "start": "22:30", "end": "06:15", "timezone": "Africa/Cairo"}})
        client.put("/api/v3/me/notification-settings", headers=A, json={"push_enabled": True})
        after = client.get("/api/v3/me/notification-settings", headers=A).json()
        assert after["push_enabled"] is True and after["kinds"]["run_failed"] is False
        assert after["quiet_hours"] == {"enabled": True, "start": "22:30", "end": "06:15", "timezone": "Africa/Cairo"}

    def test_bad_quiet_hours_are_422(self, env) -> None:
        client, _, _ = env
        for q in ({"enabled": True, "timezone": "Mars/Base"}, {"enabled": True, "start": "9pm"}):
            assert client.put("/api/v3/me/notification-settings", headers=A, json={"quiet_hours": q}).status_code == 422


class TestEngineerRunRoutes:
    async def test_rows_carry_detail_and_the_file_route_serves_the_diff(self, env) -> None:
        client, container, _ = env
        now = T0
        runs = [
            EngineerRun(id=EngineerRunId("r1"), user_id=UserId("alice"), turn_id="t", correlation_id="c", persona="engineer",
                        tool="edit_file", call_id="c1", status="succeeded", created_at=now, updated_at=now,
                        path="a.py", added=2, removed=1, diff="@@", blocks=({"type": "diff", "path": "a.py"},)),
            EngineerRun(id=EngineerRunId("r2"), user_id=UserId("alice"), turn_id="t", correlation_id="c", persona="engineer",
                        tool="run_command", call_id="c2", status="succeeded", created_at=now, updated_at=now,
                        blocks=({"type": "command", "exit_code": 0},)),
        ]
        await container.engineer_runs.record_many(runs)
        rows = {r["id"]: r for r in client.get("/api/v3/engineering/runs", headers=A).json()["runs"]}
        assert (rows["r1"]["path"], rows["r1"]["added"], rows["r1"]["removed"]) == ("a.py", 2, 1)
        assert rows["r2"]["path"] is None and rows["r2"]["blocks"][0]["exit_code"] == 0
        assert client.get("/api/v3/engineering/runs/r1", headers=A).json()["diff"] == "@@"
        assert client.get("/api/v3/engineering/runs/r1/file", headers=A).json() == {
            "path": "a.py", "added": 2, "removed": 1, "diff": "@@", "content": None}
        assert client.get("/api/v3/engineering/runs/r2/file", headers=A).status_code == 404
        await container.engineer_runs.record(EngineerRun(
            id=EngineerRunId("r3"), user_id=UserId("alice"), turn_id="t", correlation_id="c", persona="engineer",
            tool="edit_file", call_id="c3", status="succeeded", created_at=now, updated_at=now, path=".env", added=1, removed=0))
        refused = client.get("/api/v3/engineering/runs/r3/file", headers=A)
        assert refused.status_code == 403 and refused.json()["details"]["reason"] == "secret_file"
        assert client.get("/api/v3/engineering/runs/r1", headers=B).status_code == 404
        assert client.get("/api/v3/engineering/runs/r1/file", headers=B).status_code == 404
