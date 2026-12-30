"""People's chats are never training data (``docs/plans/own-egyptian-model_plan.md``, 2026-12-31).

The live privacy page says "we do not use your content to train AI models". The console's Learning
page used to read every person's rated chats and write them to a training file. These tests hold the
other half of that promise: nothing reads chats across people, nothing accepts one as an example, a
file made earlier is deleted when the server starts, and nothing else is deleted with it.
"""

from __future__ import annotations

import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from aura_core.domain.errors import ValidationError
from aura_core.domain.identifiers import UserId
from aura_core.learning import (
    CuratedExample,
    DatasetCurator,
    DatasetStatistics,
    FeedbackRecord,
    FeedbackStore,
    FileDatasetStore,
    FineTuneService,
    InMemoryDatasetStore,
    StoredDataset,
    TeamExample,
)

OLD, OLDER, TEAM = "a" * 32, "0123456789abcdef" * 2, "c" * 32
EXAMPLE = CuratedExample(prompt="q", completion="a", source_id="1", author="mona", licence="team")


def _dataset(digest: str = TEAM, example: CuratedExample = EXAMPLE) -> StoredDataset:
    return StoredDataset(
        digest=digest, examples=(example,), statistics=DatasetStatistics(accepted=1), format="chatml",
        base_model="base", jsonl=DatasetCurator.export([example]),
    )


def _write_rated_chat_files(root: Path, digest: str) -> None:
    """What the store wrote until 2026-12-31: chats, and metadata with no source."""
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{digest}.jsonl").write_text('{"messages": "a person\'s chat"}', encoding="utf-8")
    (root / f"{digest}.meta.json").write_text(json.dumps({"digest": digest}), encoding="utf-8")


class TestNothingReadsOrAcceptsAChat:
    def test_a_rated_chat_is_refused_as_an_example(self) -> None:
        chat = FeedbackRecord(id="1", prompt="My salary is?", response="It is on your payslip.", rating=5)
        with pytest.raises(ValidationError):
            DatasetCurator().curate([chat])  # type: ignore[list-item]

    def test_an_example_without_an_author_or_a_licence_is_left_out(self) -> None:
        answer = "Annual leave is 21 days a year."
        examples, statistics = DatasetCurator().curate([
            TeamExample(id="1", prompt="How long is leave?", completion=answer, author="", licence="team"),
            TeamExample(id="2", prompt="How long is leave?", completion=answer, author="mona", licence=" "),
        ])
        assert examples == []
        assert statistics.rejected_no_provenance == 2

    def test_the_feedback_store_offers_no_way_to_read_across_people(self) -> None:
        """Adding a method here means deciding again whether it hands out people's chats."""
        methods = {name for name in vars(FeedbackStore) if not name.startswith("_")}
        assert methods == {"put", "list_for_owner", "rating_counts", "deidentify_owner"}

    def test_the_training_service_is_not_given_the_feedback_store(self) -> None:
        assert "feedback" not in inspect.signature(FineTuneService).parameters

    async def test_neither_store_takes_a_dataset_without_authors(self, tmp_path: Path) -> None:
        unnamed = _dataset(example=CuratedExample(prompt="q", completion="a", source_id="1"))
        for store in (InMemoryDatasetStore(), FileDatasetStore(tmp_path)):
            with pytest.raises(ValidationError):
                await store.put(unnamed)
        assert list(tmp_path.iterdir()) == []


class TestTheFilesLeftBehind:
    async def test_they_are_deleted_and_nothing_else_is(self, tmp_path: Path) -> None:
        store = FileDatasetStore(tmp_path)
        _write_rated_chat_files(tmp_path, OLD)
        _write_rated_chat_files(tmp_path, OLDER)
        await store.put(_dataset())
        kept = {
            "notes.jsonl": "someone's notes",
            f"{OLD}.jsonl.bak": "not a name this store writes",
            f"{'A' * 32}.jsonl": "not a digest",
            f"{'a' * 31}.jsonl": "one short",
        }
        for name, text in kept.items():
            (tmp_path / name).write_text(text, encoding="utf-8")
        (tmp_path / "models").mkdir()
        _write_rated_chat_files(tmp_path / "models", OLD)  # another folder is not this store's

        assert store.remove_rated_chat_files() == 4

        assert {p.name for p in tmp_path.iterdir()} == {
            *kept, "models", f"{TEAM}.jsonl", f"{TEAM}.meta.json",
        }
        assert len(list((tmp_path / "models").iterdir())) == 2
        assert (await store.get(TEAM)).examples == (EXAMPLE,)  # type: ignore[union-attr]
        assert store.remove_rated_chat_files() == 0

    def test_half_a_pair_and_unreadable_metadata_go_too(self, tmp_path: Path) -> None:
        (tmp_path / f"{OLD}.jsonl").write_text("chat", encoding="utf-8")
        (tmp_path / f"{OLDER}.meta.json").write_text("{not json", encoding="utf-8")
        assert FileDatasetStore(tmp_path).remove_rated_chat_files() == 2

    def test_a_link_is_not_followed_or_removed(self, tmp_path: Path) -> None:
        target = tmp_path / "elsewhere.txt"
        target.write_text("keep", encoding="utf-8")
        root = tmp_path / "datasets"
        root.mkdir()
        (root / f"{OLD}.jsonl").symlink_to(target)
        assert FileDatasetStore(root).remove_rated_chat_files() == 0
        assert target.read_text(encoding="utf-8") == "keep"

    def test_no_folder_is_nothing_to_do(self, tmp_path: Path) -> None:
        assert FileDatasetStore(tmp_path / "missing").remove_rated_chat_files() == 0

    async def test_one_is_never_read_even_before_it_is_deleted(self, tmp_path: Path) -> None:
        _write_rated_chat_files(tmp_path, OLD)
        assert await FileDatasetStore(tmp_path).get(OLD) is None

    async def test_the_server_deletes_them_when_it_starts_and_keeps_the_ratings(
        self, container, tmp_path: Path, caplog
    ) -> None:
        _write_rated_chat_files(tmp_path, OLD)
        container.datasets = FileDatasetStore(tmp_path)
        rating = FeedbackRecord(id="1", prompt="p", response="r", rating=5)
        await container.feedback.put(rating, owner_id=UserId("alice"))
        await container.startup(eager_lexical_index=False)
        try:
            assert list(tmp_path.iterdir()) == []
            assert len(await container.feedback.list_for_owner(UserId("alice"))) == 1
            assert "deleted training files made from rated chats" in caplog.text
        finally:
            await container.shutdown()

    async def test_a_disk_that_refuses_does_not_stop_the_server(self, container) -> None:
        class _Refuses:
            def remove_rated_chat_files(self) -> int:
                raise PermissionError("read-only")

        container.datasets = _Refuses()
        await container.startup(eager_lexical_index=False)
        await container.shutdown()


class TestTheConsoleSeesCountsOnly:
    @staticmethod
    def _client(container, role: str = "Admin"):
        pytest.importorskip("fastapi")
        from fastapi.testclient import TestClient

        from aura_core.api import Principal, build_app

        async def authenticate(request):
            return Principal(user_id=UserId("ops"), email="ops@example.com", role=role)

        return TestClient(build_app(container, authenticator=authenticate), raise_server_exceptions=False)

    async def test_ratings_are_numbers_and_no_text(self, container) -> None:
        now = datetime.now(timezone.utc)
        for index, (rating, days) in enumerate([(5, 0), (4, 1), (1, 2), (3, 2), (5, 60)]):
            record = FeedbackRecord(id=str(index), prompt="a private question", response="an answer",
                                    rating=rating, created_at=now - timedelta(days=days))
            await container.feedback.put(record, owner_id=UserId(f"user-{index}"))
        with self._client(container) as client:
            body = client.get("/api/v3/admin/learning/ratings").json()
            assert body == {"days": 30, "good": 2, "bad": 1, "total": 4}
            assert client.get("/api/v3/admin/learning/ratings?days=90").json()["good"] == 3
            assert client.get("/api/v3/admin/learning/ratings?days=0").status_code == 422

    def test_a_customer_cannot_read_them(self, container) -> None:
        with self._client(container, role="User") as client:
            assert client.get("/api/v3/admin/learning/ratings").status_code == 403

    @pytest.mark.parametrize(("method", "path"), [
        ("GET", "/api/v3/admin/learning/recommendation"),
        ("POST", "/api/v3/admin/learning/request-approval"),
        ("GET", f"/api/v3/admin/learning/datasets/{OLD}"),
    ])
    def test_the_routes_that_made_and_exported_the_file_are_gone(
        self, container, method: str, path: str
    ) -> None:
        with self._client(container) as client:
            assert client.request(method, path, json={}).status_code == 404
