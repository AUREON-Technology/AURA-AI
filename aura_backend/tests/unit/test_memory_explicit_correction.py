"""Audit B4: an explicit correction supersedes the stale fact; an additional fact does not.

Embedding similarity cannot tell the two apart: with the production embedder
(multilingual-e5-small) "the manager is Sara" / "...is Omar" score 0.90 while the additive
"likes tea" / "likes coffee" score 0.91. A correction therefore has to be *said* (``corrects_subject``
on the engine and the API, ``corrects_earlier`` on ``remember_fact``), and it stays bound by the
trust order: a write never supersedes what the person wrote themselves with a lower-trust source.
"""

from __future__ import annotations

import pytest

from aura_core.api import Principal, build_app
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.domain.memory import MemoryKind, MemoryQuery
from aura_core.ports.runtime import ToolContext

PERSON = "api:v3:test-user"
TOOL = "tool:remember_fact:c1"


async def _recalled(memory, user, text: str) -> list[str]:
    hits = await memory.recall(MemoryQuery(owner_id=user, text=text, limit=10))
    return [h.record.content for h in hits]


class TestEngine:
    async def test_a_correction_supersedes_the_stale_fact(self, memory, user) -> None:
        sara = await memory.remember(owner_id=user, content="The user's manager is Sara",
                                     subject="manager", source=TOOL)
        omar = await memory.remember(owner_id=user, content="The user's manager is Omar",
                                     subject="manager", source=TOOL, corrects_subject=True)

        assert omar.id != sara.id and omar.metadata["replaces"] == sara.id.value
        assert (await memory._store.get(sara.id)).superseded_by == omar.id
        assert await _recalled(memory, user, "who is my manager?") == ["The user's manager is Omar"]

    async def test_an_additional_fact_on_the_same_subject_is_kept(self, memory, user) -> None:
        await memory.remember(owner_id=user, content="The user likes tea",
                              subject="drinks", source=TOOL)
        await memory.remember(owner_id=user, content="The user likes coffee",
                              subject="drinks", source=TOOL)  # no corrects_subject
        recalled = await _recalled(memory, user, "what does the user like to drink?")
        assert set(recalled) == {"The user likes tea", "The user likes coffee"}

    async def test_the_flag_without_a_subject_changes_nothing(self, memory, user) -> None:
        a = await memory.remember(owner_id=user, content="The user likes tea", source=TOOL)
        b = await memory.remember(owner_id=user, content="The user lives in Cairo",
                                  source=TOOL, corrects_subject=True)
        assert (await memory._store.get(a.id)).is_active and b.is_active

    async def test_the_subject_match_ignores_case_and_spacing(self, memory, user) -> None:
        old = await memory.remember(owner_id=user, content="The user lives in Cairo",
                                    subject="Work  Location", source=TOOL)
        await memory.remember(owner_id=user, content="The user lives in Giza",
                              subject="work location", source=TOOL, corrects_subject=True)
        assert not (await memory._store.get(old.id)).is_active

    async def test_every_stale_record_on_the_subject_is_superseded(self, memory, user) -> None:
        a = await memory.remember(owner_id=user, content="The manager is Sara", subject="manager", source=TOOL)
        b = await memory.remember(owner_id=user, content="The manager is Mona", subject="manager", source=TOOL)
        new = await memory.remember(owner_id=user, content="The manager is Omar", subject="manager",
                                    source=TOOL, corrects_subject=True)
        assert not (await memory._store.get(a.id)).is_active
        assert not (await memory._store.get(b.id)).is_active
        assert new.metadata["replaced_count"] == 2
        assert await _recalled(memory, user, "manager") == ["The manager is Omar"]

    async def test_another_subject_or_scope_is_untouched(self, memory, user) -> None:
        other_subject = await memory.remember(owner_id=user, content="The user lives in Cairo",
                                              subject="home", source=TOOL)
        other_scope = await memory.remember(owner_id=user, content="The manager is Sara",
                                            subject="manager", source=TOOL, scope="finance")
        await memory.remember(owner_id=user, content="The manager is Omar", subject="manager",
                              source=TOOL, corrects_subject=True)
        assert (await memory._store.get(other_subject.id)).is_active
        assert (await memory._store.get(other_scope.id)).is_active

    async def test_another_users_memory_is_untouched(self, memory, user) -> None:
        theirs = await memory.remember(owner_id=UserId("someone-else"), content="The manager is Sara",
                                       subject="manager", source=TOOL)
        await memory.remember(owner_id=user, content="The manager is Omar", subject="manager",
                              source=TOOL, corrects_subject=True)
        assert (await memory._store.get(theirs.id)).is_active

    async def test_arabic_is_corrected_the_same_way(self, memory, user) -> None:
        old = await memory.remember(owner_id=user, content="مدير المستخدم هو سارة",
                                    subject="المدير", source=TOOL)
        new = await memory.remember(owner_id=user, content="مدير المستخدم هو عمر",
                                    subject="المدير", source=TOOL, corrects_subject=True)
        assert not (await memory._store.get(old.id)).is_active and new.is_active


class TestTrustOrderStillHolds:
    async def test_a_tool_correction_never_overrides_what_the_person_wrote(self, memory, user) -> None:
        stated = await memory.remember(owner_id=user, content="The user's manager is Sara",
                                       subject="manager", source=PERSON)
        kept = await memory.remember(owner_id=user, content="The user's manager is Omar",
                                     subject="manager", source=TOOL, corrects_subject=True)
        assert kept.id == stated.id and kept.content == "The user's manager is Sara"
        assert await memory._store.count(user) == 1, "the lower-trust write must not have been stored"

    async def test_the_person_correcting_themself_wins(self, memory, user) -> None:
        stated = await memory.remember(owner_id=user, content="The user's manager is Sara",
                                       subject="manager", source=PERSON)
        new = await memory.remember(owner_id=user, content="The user's manager is Omar",
                                    subject="manager", source=PERSON, corrects_subject=True)
        assert not (await memory._store.get(stated.id)).is_active and new.is_active

    async def test_the_person_may_supersede_a_tool_stored_fact(self, memory, user) -> None:
        tool_made = await memory.remember(owner_id=user, content="The user's manager is Sara",
                                          subject="manager", source=TOOL)
        await memory.remember(owner_id=user, content="The user's manager is Omar",
                              subject="manager", source=PERSON, corrects_subject=True)
        assert not (await memory._store.get(tool_made.id)).is_active


class TestRememberFactTool:
    def _ctx(self, user) -> ToolContext:
        return ToolContext(user_id=user, correlation_id="c1", deadline_s=10.0)

    async def test_corrects_earlier_replaces_the_earlier_fact(self, tools, memory, user) -> None:
        tool = tools.get("remember_fact")
        await tool.execute({"fact": "The user's manager is Sara", "subject": "manager"}, self._ctx(user))
        await tool.execute({"fact": "The user's manager is Omar", "subject": "manager",
                            "corrects_earlier": True}, self._ctx(user))
        assert await _recalled(memory, user, "who is my manager?") == ["The user's manager is Omar"]

    async def test_without_the_flag_both_facts_stand(self, tools, memory, user) -> None:
        tool = tools.get("remember_fact")
        await tool.execute({"fact": "The user likes tea", "subject": "drinks"}, self._ctx(user))
        await tool.execute({"fact": "The user likes coffee", "subject": "drinks"}, self._ctx(user))
        active = await memory._store.list_for_owner(user)
        assert sorted(r.content for r in active) == ["The user likes coffee", "The user likes tea"]

    async def test_a_correction_needs_a_subject(self, tools, user) -> None:
        with pytest.raises(ToolExecutionError, match="needs a subject"):
            await tools.get("remember_fact").execute(
                {"fact": "The user's manager is Omar", "corrects_earlier": True}, self._ctx(user))

    async def test_the_tool_advertises_the_parameter(self, tools) -> None:
        names = {p.name for p in tools.spec("remember_fact").parameters}
        assert {"fact", "subject", "corrects_earlier"} <= names


class TestMemoryApi:
    def _client(self, container):
        from fastapi.testclient import TestClient

        async def authenticator(request):
            return Principal(user_id=UserId("api-user"), email="", role="User", capabilities=(),
                             email_verified=True)

        return TestClient(build_app(container, authenticator=authenticator))

    async def test_a_correcting_write_supersedes_through_the_api(self, container) -> None:
        await container.startup()
        with self._client(container) as client:
            h = {"authorization": "Bearer x", "idempotency-key": "k1"}
            r1 = client.post("/api/v3/memory", json={"content": "The user's manager is Sara",
                                                     "subject": "manager"}, headers=h)
            h2 = {"authorization": "Bearer x", "idempotency-key": "k2"}
            r2 = client.post("/api/v3/memory", json={"content": "The user's manager is Omar",
                                                     "subject": "manager",
                                                     "corrects_subject": True}, headers=h2)
            assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
        old = await container.memory._store.get(
            __import__("aura_core.domain.identifiers", fromlist=["MemoryId"]).MemoryId(r1.json()["id"]))
        assert old is not None and not old.is_active
