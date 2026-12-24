"""The public library holds no adult content (owner decision, 2026-12-24).

The refresh leaves adult articles out, search hides the ones stored before it did, and a Super Admin
sees both in the console and can allow or remove them. A person's own documents are never judged.
"""

from __future__ import annotations

import time

import pytest

from aura_core.domain import DocumentId, UserId
from aura_core.domain.knowledge import KnowledgeSource, LicenseStatus, SourceType
from aura_core.knowledge.content_policy import ALLOWED_KEY, HELD_KEY, LibraryPolicy, is_adult_content
from aura_core.learning.knowledge_refresh import KnowledgeRefreshPipeline
from aura_core.learning.open_apis import DEFAULT_TOPICS, MAX_TOPICS
from aura_core.learning.sources import FetchedDocument, InMemorySourceRegistry, StaticSourceFetcher

ADULT_TITLE = "إباحية"
ADULT_BODY = "الإباحية هي تصوير المواضيع الجنسية بقصد الإثارة، ولها تاريخ طويل في الفنون القديمة."
CLEAN_BODY = "الفنون القديمة في مصر تشمل النحت والرسم على جدران المعابد، ولها تاريخ طويل."


class TestWhatCounts:
    @pytest.mark.parametrize("title", [
        "إباحية", "الإباحية", "مواقع إباحية", "أفلام بورنو", "Pornography", "Pornhub", "Oral sex",
        "Adult film", "OnlyFans", "جنس فموي",
    ])
    def test_adult_titles(self, title: str) -> None:
        assert is_adult_content(title)

    @pytest.mark.parametrize("title", [
        "إدمان الإباحية", "علاج إدمان المواد الإباحية", "Pornography addiction", "Laws on pornography",
        "Child sexual abuse prevention", "Sexual health", "الصحة الجنسية", "إباحة", "التربية الجنسية",
        "Sexual reproduction", "Breast cancer", "Essex", "Sussex County", "جنس (تصنيف)", "التكاثر الجنسي", "",
    ])
    def test_health_law_and_everything_else_stay(self, title: str) -> None:
        assert not is_adult_content(title)

    def test_the_opening_says_what_a_person_or_site_is(self) -> None:
        assert is_adult_content("Jane Doe", "Jane Doe (born 1990) is an American pornographic actress.")
        assert is_adult_content("فلانة", "فلانة هي ممثلة أمريكية إباحية ولدت عام ١٩٩٠.")
        assert not is_adult_content("Jane Doe", "Jane Doe is a novelist. " + "Her books are read widely. " * 30
                                    + "She once wrote about a pornographic actress.")


def _source(**changes) -> KnowledgeSource:
    base = dict(id="wiki", type=SourceType.WEB, uri="https://ar.wikipedia.org/",
                license_spdx="CC-BY-4.0", license_status=LicenseStatus.APPROVED)
    base.update(changes)
    return KnowledgeSource(**base)


def _articles(prefix: str = "wiki") -> list[FetchedDocument]:
    return [
        FetchedDocument(title=ADULT_TITLE, content=ADULT_BODY, document_id=DocumentId(f"{prefix}:adult"),
                        uri="https://ar.wikipedia.org/wiki/x"),
        FetchedDocument(title="الفن المصري القديم", content=CLEAN_BODY, document_id=DocumentId(f"{prefix}:clean")),
    ]


async def _refresh(knowledge, index_manager, registry, *, dry_run: bool = False):
    await index_manager.ensure_ready()
    return await KnowledgeRefreshPipeline(
        registry=registry, fetcher=StaticSourceFetcher({"wiki": _articles()}),
        knowledge=knowledge, index_manager=index_manager, max_documents=100,
    ).run(dry_run=dry_run)


class TestTheRefresh:
    async def test_an_adult_article_is_not_stored_and_is_listed(self, knowledge, index_manager, documents) -> None:
        registry = InMemorySourceRegistry([_source()])
        report = await _refresh(knowledge, index_manager, registry)
        assert report.as_dict()["sources"][0]["adult"] == 1
        assert await documents.get(DocumentId("wiki:adult")) is None
        assert await documents.get(DocumentId("wiki:clean")) is not None
        [held] = (await registry.get("wiki")).metadata[HELD_KEY]
        assert held == {"id": "wiki:adult", "title": ADULT_TITLE, "uri": "https://ar.wikipedia.org/wiki/x"}

    async def test_a_dry_run_writes_no_list(self, knowledge, index_manager) -> None:
        registry = InMemorySourceRegistry([_source()])
        report = await _refresh(knowledge, index_manager, registry, dry_run=True)
        assert report.as_dict()["sources"][0]["adult"] == 1
        assert HELD_KEY not in (await registry.get("wiki")).metadata

    async def test_an_allowed_article_is_stored(self, knowledge, index_manager, documents) -> None:
        registry = InMemorySourceRegistry([_source(metadata={ALLOWED_KEY: ["wiki:adult"]})])
        await _refresh(knowledge, index_manager, registry)
        assert await documents.get(DocumentId("wiki:adult")) is not None

    async def test_a_persons_own_source_is_never_judged(self, knowledge, index_manager, documents, user) -> None:
        registry = InMemorySourceRegistry([_source(owner_id=user)])
        await _refresh(knowledge, index_manager, registry)
        assert await documents.get(DocumentId("wiki:adult")) is not None


async def _store(knowledge, *, owner: UserId | None = None) -> None:
    for article in _articles():
        await knowledge.ingest(
            title=article.title, content=article.content, document_id=article.document_id,
            owner_id=owner, metadata={"source_id": "wiki"},
        )


async def _found(knowledge, user: UserId) -> set[str]:
    result = await knowledge.retrieve("تاريخ الفنون القديمة", owner_id=user, include_global=True, score_threshold=0.0)
    return {c.chunk.document_id.value for c in result.chunks}


class TestSearch:
    async def test_a_stored_adult_article_is_hidden_from_everyone(self, knowledge, user) -> None:
        await _store(knowledge)
        assert await _found(knowledge, user) == {"wiki:clean"}

    async def test_a_persons_own_document_is_found_whatever_it_is_about(self, knowledge, user) -> None:
        await _store(knowledge, owner=user)
        assert "wiki:adult" in await _found(knowledge, user)

    async def test_an_allow_shows_it_again_within_the_minute(self, knowledge, documents, user) -> None:
        now = [0.0]
        allowed: list[str] = []

        async def read() -> list[str]:
            return list(allowed)

        knowledge._library_policy = LibraryPolicy(documents=documents, allowed=read, monotonic=lambda: now[0])
        await _store(knowledge)
        assert "wiki:adult" not in await _found(knowledge, user)
        allowed.append("wiki:adult")
        now[0] = 61.0
        assert "wiki:adult" in await _found(knowledge, user)

    async def test_an_unreadable_allow_list_keeps_it_hidden(self, knowledge, documents, user) -> None:
        async def broken() -> list[str]:
            raise RuntimeError("database away")

        knowledge._library_policy = LibraryPolicy(documents=documents, allowed=broken)
        await _store(knowledge)
        assert await _found(knowledge, user) == {"wiki:clean"}


pytest.importorskip("fastapi")


def _client(container, *, role: str = "SuperAdmin"):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app

    async def authenticator(_request) -> Principal:
        return Principal(
            user_id=UserId("op-1"), email="op@example.com", role=role,
            capabilities=("admin.act", "admin.super") if role == "SuperAdmin" else ("admin.act",),
        )

    return TestClient(build_app(container, authenticator=authenticator))


BASE = "/api/v3/admin/knowledge/held-back"


class TestTheConsole:
    async def _ready(self, container) -> None:
        await container.startup()
        await container.sources.register(_source(metadata={HELD_KEY: [
            {"id": "wiki:adult", "title": ADULT_TITLE, "uri": "https://ar.wikipedia.org/wiki/x"},
            {"id": "wiki:new", "title": "بورنو", "uri": "https://ar.wikipedia.org/wiki/y"},
        ]}))
        await _store(container.knowledge)

    async def test_stored_and_skipped_articles_are_listed_once(self, container) -> None:
        await self._ready(container)
        with _client(container, role="Admin") as client:
            body = client.get(BASE).json()
        assert {(a["document_id"], a["stored"]) for a in body["articles"]} == {
            ("wiki:adult", True), ("wiki:new", False)}
        assert body["allowed"] == []

    async def test_allow_then_hold_again(self, container) -> None:
        await self._ready(container)
        payload = {"source_id": "wiki", "document_id": "wiki:adult"}
        with _client(container) as client:
            assert client.post(f"{BASE}/allow", json=payload).status_code == 200
            body = client.get(BASE).json()
            assert [a["document_id"] for a in body["allowed"]] == ["wiki:adult"]
            assert [a["document_id"] for a in body["articles"]] == ["wiki:new"]
            assert client.post(f"{BASE}/allow", json={**payload, "allowed": False}).status_code == 200
            assert client.get(BASE).json()["allowed"] == []
            events = client.get("/api/v3/admin/audit?action=admin.library.allow").json()["events"]
        assert len(events) == 1

    async def test_the_allow_reaches_the_engines_own_policy(self, container) -> None:
        await self._ready(container)
        with _client(container) as client:
            client.post(f"{BASE}/allow", json={"source_id": "wiki", "document_id": "wiki:adult"})
        assert await container._allowed_articles() == ["wiki:adult"]

    async def test_remove_deletes_a_held_article_and_nothing_else(self, container) -> None:
        await self._ready(container)
        with _client(container) as client:
            assert client.post(f"{BASE}/remove", json={"document_id": "wiki:clean"}).status_code == 422
            assert client.post(f"{BASE}/remove", json={"document_id": "nope"}).status_code == 404
            assert client.post(f"{BASE}/remove", json={"document_id": "wiki:adult"}).status_code == 200
        assert [d.id.value for d in await container.documents.list_active(owner_id=None)] == ["wiki:clean"]

    async def test_a_persons_document_cannot_be_removed_here(self, container, user) -> None:
        await container.startup()
        await _store(container.knowledge, owner=user)
        with _client(container) as client:
            assert client.post(f"{BASE}/remove", json={"document_id": "wiki:adult"}).status_code == 404

    async def test_only_a_super_admin_decides(self, container) -> None:
        await self._ready(container)
        with _client(container, role="Admin") as client:
            assert client.post(f"{BASE}/allow", json={"source_id": "wiki", "document_id": "wiki:adult"}).status_code == 403
            assert client.post(f"{BASE}/remove", json={"document_id": "wiki:adult"}).status_code == 403
            assert client.put("/api/v3/admin/sources/wiki/topics", json={"topics": ["x"]}).status_code == 403
        with _client(container, role="User") as client:
            assert client.get(BASE).status_code == 403

    async def test_topics_are_shown_and_changed(self, container) -> None:
        await self._ready(container)
        await container.sources.register(_source(id="paper", uri="https://arxiv.org/"))
        url = "/api/v3/admin/sources/wiki/topics"
        with _client(container) as client:
            listed = {s["id"]: s for s in client.get("/api/v3/admin/sources").json()["sources"]}
            assert listed["wiki"]["topics"] == list(DEFAULT_TOPICS["ar"]) and "topics" not in listed["paper"]
            changed = client.put(url, json={"topics": [" الفيزياء ", "الفيزياء", "الأدب  العربي"]})
            assert changed.json()["source"]["topics"] == ["الفيزياء", "الأدب العربي"]
            assert client.put(url, json={"topics": []}).json()["source"]["topics"] == list(DEFAULT_TOPICS["ar"])
            assert client.put(url, json={"topics": ["x"] * (MAX_TOPICS + 1)}).status_code == 422
            assert client.put(url, json={"topics": ["x" * 61]}).status_code == 422
            assert client.put("/api/v3/admin/sources/paper/topics", json={"topics": ["x"]}).status_code == 422
        # The held list survives a topics change: metadata is merged, not replaced.
        assert HELD_KEY in (await container.sources.get("wiki")).metadata


def test_the_word_lists_are_quick_on_a_long_article() -> None:
    started = time.perf_counter()
    for _ in range(200):
        is_adult_content("مقال طويل " * 20, "نص عادي عن العلوم والفنون " * 2000)
    assert time.perf_counter() - started < 5
