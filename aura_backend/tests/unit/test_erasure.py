"""Admin erasure reaches every aura_core store it claims to.

``POST /api/v3/admin/users/{subject}/forget`` used to soft-delete six v2 tables and answer
``forgotten: true`` while the user's memories and their vectors, knowledge documents (whose
tombstones keep chunk text), agent-written personal-OS records and server-side transcripts all
stayed. These drive ``_erase_core`` through the real in-memory container.
"""

from __future__ import annotations

from datetime import datetime, timezone

from api.admin_platform import _erase_core
from aura_core.domain.identifiers import PersonalOsRecordId, SessionId, UserId
from aura_core.domain.personal_os import PersonalOsRecord, RecordKind

ALICE = UserId("alice-sub")
BOB = UserId("bob-sub")


async def _seed(container, owner: UserId) -> None:
    await container.memory.remember(owner_id=owner, content=f"{owner.value} likes tea.", subject="drink")
    doc = await container.knowledge.ingest(
        content=f"# Notes\n\n{owner.value}'s private notes about the Cairo office.", title="notes",
        owner_id=owner,
    )
    # A document deleted earlier: its tombstone still holds chunk text.
    old = await container.knowledge.ingest(
        content=f"# Old\n\n{owner.value}'s deleted draft text.", title="old", owner_id=owner,
    )
    await container.knowledge.delete_document(old.document.id, owner_id=owner)
    now = datetime.now(timezone.utc)
    await container.personal_os_store.put(PersonalOsRecord(
        id=PersonalOsRecordId.new(), owner_id=owner, kind=RecordKind.TASK,
        fields={"title": "call the bank"}, created_at=now, updated_at=now,
    ))
    await container.episodic.append(
        SessionId("c1"), owner, user_message="hello", assistant_message="hi",
    )
    assert doc is not None


async def _state(container, owner: UserId) -> dict:
    documents = container.documents
    return {
        "memories": len(await container.memory._store.list_for_owner(owner, include_superseded=True)),
        "document_rows": sum(
            1 for d in documents._documents.values()
            if d.owner_id is not None and d.owner_id.value == owner.value
        ),
        "personal_os": len(await container.personal_os_store.list_for_owner(owner)),
        "transcript": len((await container.episodic.history(SessionId("c1"), owner))[0].messages),
    }


async def test_every_store_is_emptied_for_the_user_and_only_the_user(container) -> None:
    await _seed(container, ALICE)
    await _seed(container, BOB)
    await container.knowledge.ingest(content="# Global\n\nCompany holidays.", title="global")

    counts, failed = await _erase_core(container, ALICE.value, {"c1"})

    assert failed == []
    assert counts["memories"] == 1
    assert counts["documents"] == 2, "the earlier-deleted document's rows must go too"
    assert counts["personal_os_records"] == 1
    assert await _state(container, ALICE) == {
        "memories": 0, "document_rows": 0, "personal_os": 0, "transcript": 0,
    }
    bob = await _state(container, BOB)
    assert bob["memories"] == 1 and bob["document_rows"] == 2 and bob["personal_os"] == 1
    assert bob["transcript"] > 0
    assert any(d.owner_id is None for d in container.documents._documents.values())


async def test_erased_knowledge_is_not_retrievable(container) -> None:
    await _seed(container, ALICE)

    await _erase_core(container, ALICE.value, set())

    result = await container.knowledge.retrieve("Cairo office notes", owner_id=ALICE)
    assert not result.chunks and not result.below_threshold


async def test_a_failing_store_is_reported_not_swallowed(container, monkeypatch) -> None:
    async def broken(owner_id):
        raise RuntimeError("store down")

    monkeypatch.setattr(container.memory, "forget_owner", broken)

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == ["memories"]
    assert "documents" in counts


# ---- stores the account row's cascade never reached (push, remote control, agent runs, limits) ----

async def _seed_owner_keyed_rows(container, owner: UserId) -> None:
    import uuid
    from datetime import timedelta

    from aura_core.domain.agent_runs import AgentRun, AgentStep
    from aura_core.domain.identifiers import AgentRunId, AgentStepId
    from aura_core.domain.remote import DeviceLink, PairingKey

    now = datetime.now(timezone.utc)
    await container.push_notifier.register(owner.value, f"dev-{owner.value}", f"tok-{owner.value}", "android")
    store = container.remote_control
    await store.create_key(PairingKey(pairing_id=f"pk-{owner.value}", owner_id=owner.value, key="ABCDEFGHJKMN",
                                      created_at=now, expires_at=now + timedelta(minutes=10)))
    await store.link_with_key(owner.value, "ABCDEFGHJKMN",
                              DeviceLink(link_id=f"ln-{owner.value}", owner_id=owner.value, device_name="pc",
                                         platform="linux", created_at=now), now)
    await store.note_failed_accept(owner.value, now)
    run = AgentRun(id=AgentRunId(str(uuid.uuid4())), user_id=owner, agent_id="engineer", turn_id="t",
                   correlation_id="c", status="running", created_at=now, updated_at=now)
    await container.agent_runs.save_run(run)
    await container.agent_runs.append_step(AgentStep(
        id=AgentStepId(str(uuid.uuid4())), run_id=run.id, user_id=owner, seq=0, iteration=1,
        phase="execute", kind="tool_call", created_at=now))
    await container.plans.set_token_limit("root", owner.value, 1000)


async def _owner_keyed_state(container, owner: UserId) -> dict:
    store = container.remote_control
    return {
        "push": len(await container.push_notifier._store.for_user(owner.value)),
        "links": len(await store.list_links(owner.value)),
        "keys": len(await store.get_key(owner.value, f"pk-{owner.value}") and [1] or []),
        "runs": len(await container.agent_runs.list_runs(owner)),
        "limit": 1 if await container.plans.token_limits.get(owner.value) else 0,
    }


async def test_owner_keyed_tables_without_a_users_fk_are_erased(container) -> None:
    await _seed_owner_keyed_rows(container, ALICE)
    await _seed_owner_keyed_rows(container, BOB)
    assert await _owner_keyed_state(container, ALICE) == {"push": 1, "links": 1, "keys": 1, "runs": 1, "limit": 1}

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == []
    for step in ("push_devices", "remote_control", "agent_runs", "token_limits"):
        assert step in counts
    assert await _owner_keyed_state(container, ALICE) == {"push": 0, "links": 0, "keys": 0, "runs": 0, "limit": 0}
    assert await _owner_keyed_state(container, BOB) == {"push": 1, "links": 1, "keys": 1, "runs": 1, "limit": 1}


async def test_generated_documents_are_erased_with_the_account_and_only_that_account(container) -> None:
    """OD-4 (owner decision, 2026-12-10): the PDFs an agent wrote go with the account (ADR-074)."""
    from tests.unit.test_generated_documents_store import BIG, doc

    store = container.generated_documents
    for owner in (ALICE, BOB):
        for n in range(2):
            record, data = doc(owner.value, title=f"Report {n}")
            await store.put(record, data, BIG)
    assert (await store.usage(ALICE.value)).documents == 2

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == []
    assert counts["generated_documents"] == 2
    assert await store.list(ALICE.value, limit=10) == []
    assert (await store.usage(ALICE.value)).documents == 0
    assert (await store.usage(BOB.value)).documents == 2


async def test_a_failing_document_store_is_reported_so_the_account_row_is_kept(container, monkeypatch) -> None:
    async def broken(owner_id):
        raise RuntimeError("store down")

    monkeypatch.setattr(container.generated_documents, "delete_all_for_owner", broken)

    _counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == ["generated_documents"]


def test_agent_run_history_is_no_longer_listed_as_not_erased() -> None:
    from api.admin_platform import NOT_ERASED

    assert "agent run history" not in NOT_ERASED


async def test_feedback_keeps_only_the_rating_and_date_and_loses_every_link(container) -> None:
    """D-3 / ST-003 (owner decision 2026-12-10): erasure used to leave feedback rows -- the verbatim
    prompt and answer -- untouched. Now the rating and its date stay; the text, the turn link and the
    owner go, and the owner left behind is the same for every erased person."""
    import uuid

    from aura_core.learning.curation import FeedbackRecord
    from aura_core.learning.feedback import ERASED_OWNER

    created = datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc)
    for owner in (ALICE, BOB):
        await container.feedback.put(FeedbackRecord(
            id=str(uuid.uuid4()), prompt=f"{owner.value} asked about the Cairo office",
            response="the answer", rating=2, correction="a better answer", created_at=created,
            metadata={"turn_id": "turn-1", "comment": "too vague"},
        ), owner_id=owner)

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == [] and counts["feedback_deidentified"] == 1
    assert await container.feedback.list_for_owner(ALICE) == []
    erased = await container.feedback.list_for_owner(UserId(ERASED_OWNER))
    assert len(erased) == 1
    kept = erased[0]
    assert (kept.rating, kept.created_at) == (2, created)
    assert kept.prompt == kept.response == "" and kept.correction is None
    assert not dict(kept.metadata) and kept.user_ref == ERASED_OWNER
    assert "alice" not in repr(kept).lower()
    bob = await container.feedback.list_for_owner(BOB)
    assert len(bob) == 1 and bob[0].prompt.startswith("bob-sub")


def test_feedback_is_described_as_ratings_only_in_not_erased() -> None:
    from api.admin_platform import NOT_ERASED

    assert "feedback records" not in NOT_ERASED
    assert any(item.startswith("feedback ratings") for item in NOT_ERASED)


# -- ST-003 / ST-022: idempotency keys, undelivered outbox entries, the per-user files folder --------

def _pseudonym(owner: str) -> str:
    import hashlib

    return "erased:" + hashlib.sha256(owner.encode("utf-8")).hexdigest()[:12]


class TestScrubForErasure:
    """The one rule both outbox adapters apply (``domain.outbox.scrub_for_erasure``)."""

    def test_a_document_event_of_the_person_is_deleted(self) -> None:
        from aura_core.domain.outbox import scrub_for_erasure

        assert scrub_for_erasure({"owner_id": "alice"}, names=["alice"], pseudonym="p") == ("delete", None)

    def test_a_tool_call_journal_keeps_its_audit_rows_under_the_pseudonym(self) -> None:
        from aura_core.domain.outbox import scrub_for_erasure

        payload = {"audit": [{"actor": "alice@example.com", "source_ip": "10.0.0.1", "action": "tool.x"},
                             {"actor": "bob", "source_ip": "10.0.0.2", "action": "tool.y"}],
                   "invoked": [{"user_id": "alice", "tool": "x"}, {"user_id": "bob", "tool": "y"}]}
        action, out = scrub_for_erasure(payload, names=["alice", "alice@example.com"], pseudonym="erased:1")
        assert action == "rewrite"
        assert out["audit"][0] == {"actor": "erased:1", "source_ip": None, "action": "tool.x"}
        assert out["audit"][1]["actor"] == "bob" and out["audit"][1]["source_ip"] == "10.0.0.2"
        assert [r["user_id"] for r in out["invoked"]] == ["erased:1", "bob"]

    def test_nothing_of_the_person_is_kept_as_is(self) -> None:
        from aura_core.domain.outbox import scrub_for_erasure

        payload = {"owner_id": "bob", "audit": [{"actor": "bob"}]}
        assert scrub_for_erasure(payload, names=["alice"], pseudonym="p") == ("keep", payload)


async def test_idempotency_keys_and_outbox_entries_go_with_the_account(container) -> None:
    from datetime import timedelta

    from aura_core.domain.events import DocumentIngested, ToolCallsRecorded
    from aura_core.domain.identifiers import DocumentId

    now = datetime.now(timezone.utc)
    for owner in (ALICE, BOB):
        await container.idempotency.claim(user_id=owner, operation="POST /chat", key="k1", request_hash="h",
                                          now=now, ttl=timedelta(days=1), lease=timedelta(minutes=5))
    outbox = container.event_outbox
    await outbox.enqueue(DocumentIngested(document_id=DocumentId("d1"), owner_id=ALICE))
    await outbox.enqueue(DocumentIngested(document_id=DocumentId("d2"), owner_id=BOB))
    await outbox.enqueue(ToolCallsRecorded(audit=({"actor": ALICE.value, "source_ip": "1.2.3.4", "action": "t"},),
                                           invoked=({"user_id": ALICE.value, "tool": "t"},)))

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == []
    assert counts["idempotency_keys"] == 1
    assert counts["event_outbox"] == 2
    left = [entry.payload for entry in await outbox.claim_batch(limit=10)]
    assert {"owner_id": BOB.value} .items() <= next(p for p in left if p.get("owner_id")).items()
    journal = next(p for p in left if "audit" in p)
    assert journal["audit"][0]["actor"] == _pseudonym(ALICE.value) and journal["audit"][0]["source_ip"] is None
    assert journal["invoked"][0]["user_id"] == _pseudonym(ALICE.value)
    assert ALICE.value not in repr(left)
    # Bob's key is untouched: claiming it again is not a fresh claim.
    from aura_core.domain.idempotency import ClaimOutcome

    again = await container.idempotency.claim(user_id=BOB, operation="POST /chat", key="k1", request_hash="h",
                                              now=now, ttl=timedelta(days=1), lease=timedelta(minutes=5))
    assert again.outcome is not ClaimOutcome.CLAIMED


async def test_the_per_user_files_folder_goes_and_nothing_outside_it(container, tmp_path, monkeypatch) -> None:
    from dataclasses import replace

    from aura_core.tools.per_user_workspace import user_directory_name

    root = tmp_path / "files"
    mine = root / user_directory_name(ALICE.value)
    theirs = root / user_directory_name(BOB.value)
    for folder in (mine / "sub", theirs):
        folder.mkdir(parents=True)
    (mine / "sub" / "notes.txt").write_text("alice's notes", encoding="utf-8")
    (theirs / "notes.txt").write_text("bob's notes", encoding="utf-8")
    settings = container.settings
    monkeypatch.setattr(container, "settings", replace(
        settings, tools=replace(settings.tools, files_root=str(root), files_per_user=True)))

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == [] and counts["files_directory"] == 1
    assert not mine.exists()
    assert (theirs / "notes.txt").read_text(encoding="utf-8") == "bob's notes"


def test_idempotency_keys_are_no_longer_listed_as_not_erased() -> None:
    from api.admin_platform import NOT_ERASED

    assert not any("idempotency" in item for item in NOT_ERASED)


# -- skills and proposals (migration 0055) and tool usage counts (migration 0056) --------------------

async def test_skills_and_proposals_go_with_the_account_and_only_that_account(container) -> None:
    """ADR-076: approved skills and pending proposals key on a plain text owner, so nothing but this
    step removes them."""
    from aura_core.domain.skills import SkillProposal, new_skill_id

    store = container.skills_store
    created = datetime(2026, 12, 12, tzinfo=timezone.utc)
    for owner in (ALICE, BOB):
        for n in range(2):
            proposal = await store.add_proposal(SkillProposal(
                id=new_skill_id(), owner_id=owner, name=f"Skill {n}", description="Fill PDF forms",
                body="Open the form and fill each field.", source=f"acme/skills/s{n}/SKILL.md",
                status="pending", created_at=created,
            ))
        await store.approve(owner, proposal.id)
    assert len(await store.list_skills(ALICE)) == 1
    assert len(await store.list_proposals(ALICE)) == 1

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == []
    assert counts["skills"] == 3, "one approved skill and both proposals (pending and approved)"
    assert await store.list_skills(ALICE) == []
    for status in ("pending", "approved", "dismissed"):
        assert await store.list_proposals(ALICE, status=status) == []
    assert len(await store.list_skills(BOB)) == 1
    assert len(await store.list_proposals(BOB)) == 1


async def test_tool_usage_counts_go_with_the_account_and_only_that_account(container, monkeypatch) -> None:
    """FR-TL-02: the per-person daily call counts. The default container builds no counter (no cap
    is configured), so one is put in its place as a deployment with caps would have."""
    from aura_core.adapters.tool_usage import InMemoryToolUsageCounter

    usage = InMemoryToolUsageCounter()
    monkeypatch.setattr(container, "tool_usage", usage, raising=False)
    for owner in (ALICE, BOB):
        await usage.admit(owner.value, "web_search", "2026-12-12", 50)
        await usage.admit(owner.value, "fetch_url", "2026-12-12", 50)

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == []
    assert counts["tool_usage"] == 2
    assert await usage.used(ALICE.value, "web_search", "2026-12-12") == 0
    assert await usage.used(ALICE.value, "fetch_url", "2026-12-12") == 0
    assert await usage.used(BOB.value, "web_search", "2026-12-12") == 1


async def test_no_tool_usage_step_runs_without_a_counter(container, monkeypatch) -> None:
    # The container always builds one now (a plan cap can appear at runtime); a deployment without it
    # must still erase cleanly.
    monkeypatch.setattr(container, "tool_usage", None, raising=False)

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == [] and "tool_usage" not in counts


async def test_a_failing_skill_store_is_reported_so_the_account_row_is_kept(container, monkeypatch) -> None:
    async def broken(owner_id):
        raise RuntimeError("store down")

    monkeypatch.setattr(container.skills_store, "delete_for_owner", broken)

    _counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == ["skills"]


def test_skills_and_tool_usage_are_not_listed_as_not_erased() -> None:
    from api.admin_platform import NOT_ERASED

    assert not any("skill" in item or "tool usage" in item for item in NOT_ERASED)


# -- KAN-227: the stores the audit found missing ---------------------------------------------


async def test_knowledge_sources_invites_and_memberships_go_with_the_account(container) -> None:
    from aura_core.domain.knowledge import KnowledgeSource, SourceType
    from aura_core.domain.tenancy import WorkspaceRole

    for owner in (ALICE, BOB):
        await container.sources.register(KnowledgeSource(
            id=f"src-{owner.value}", type=SourceType.WEB, uri="https://example.com/feed", owner_id=owner))
    await container.sources.register(KnowledgeSource(
        id="src-global", type=SourceType.WEB, uri="https://example.com/public", owner_id=None))
    tenancy = container.tenancy
    team = await tenancy.create_team(ALICE.value, "Alice's team", owner_email="alice@example.com")
    await tenancy.invite(ALICE.value, team.id, "carol@example.com", WorkspaceRole.MEMBER)
    other = await tenancy.create_team(BOB.value, "Bob's team", owner_email="bob@example.com")
    await tenancy.invite(BOB.value, other.id, "dan@example.com", WorkspaceRole.MEMBER)

    counts, failed = await _erase_core(container, ALICE.value, set(), aliases={"alice@example.com"})

    assert failed == []
    assert counts["knowledge_sources"] == 1
    assert counts["team_memberships_and_invites"] >= 2     # the invite she sent and her membership
    remaining = {s.id for s in await container.sources.list_all()}
    assert remaining == {"src-bob-sub", "src-global"}
    assert await container.tenancy.store.list_invites(team.id) == []
    assert len(await container.tenancy.store.list_invites(other.id)) == 1   # Bob's is untouched
    assert await container.tenancy.store.memberships_of(ALICE.value) == []
    assert await container.tenancy.store.memberships_of(BOB.value) != []


async def test_a_workspace_checkout_on_disk_is_removed_with_the_account(container) -> None:
    """``aura_agent_workspaces.workspace_path`` is a checkout of the person's code on this host.
    Erasing the account removes the row *and* the directory, and not anyone else's."""
    from pathlib import Path

    from aura_core.adapters.coding_fakes import InMemorySandboxRunner
    from aura_core.adapters.memory_stores import InMemoryWorkspaceStore
    from aura_core.tools.workspaces import WorkspaceManager

    runner, store = InMemorySandboxRunner(), InMemoryWorkspaceStore()
    container.workspace_manager = WorkspaceManager(
        runner=runner, store=store, max_workspaces=4, max_running=4, min_free_memory_mb=0,
        max_workspaces_per_user=3, max_running_per_user=3,
    )
    opened = {}
    for owner in (ALICE, BOB):
        for repo in ("acme/app", "acme/lib"):
            ws = await container.workspace_manager.open(owner, repo)
            await runner.write_file(ws.handle, "secret.txt", f"{owner.value} code")
            opened[(owner.value, repo)] = Path(await runner.workspace_path(ws.handle))
    assert all(p.exists() for p in opened.values())

    counts, failed = await _erase_core(container, ALICE.value, set())

    assert failed == []
    assert counts["cloud_sandboxes"] >= 2
    assert not any(p.exists() for (who, _), p in opened.items() if who == ALICE.value)
    assert all(p.exists() for (who, _), p in opened.items() if who == BOB.value)
    assert list(await store.list_for_user(ALICE)) == []
    assert len(list(await store.list_for_user(BOB))) == 2
