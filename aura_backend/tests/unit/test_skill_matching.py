"""Prompt-to-skill matching (ADR-076): the library, the matcher, the stores, the listed online
sources, a turn's skill step, and the person's skills API."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from aura_core.adapters.github_skill_source import GitHubSkillSource, parse_skill_sources
from aura_core.adapters.skills import InMemorySkillStore
from aura_core.api import Principal, build_app
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.skills import Skill, SkillProposal, new_skill_id
from aura_core.skills import SkillMatcher, SkillService, load_library
from aura_core.skills.service import read_project_skills
from tests.platform_marks import needs_symlinks

ALICE = UserId("alice")
BOB = UserId("bob")
NOW = datetime(2026, 12, 12, tzinfo=timezone.utc)


def _proposal(owner: UserId = ALICE, source: str = "acme/skills/pdf/SKILL.md", **kw) -> SkillProposal:
    base = dict(id=new_skill_id(), owner_id=owner, name="PDF forms", description="Fill PDF forms",
                body="Open the form and fill each field.", source=source, status="pending", created_at=NOW)
    return SkillProposal(**{**base, **kw})


def _skill(name: str, description: str, origin: str = "library", body: str = "Do it well.") -> Skill:
    return Skill(id=name, name=name, description=description, body=body, origin=origin, source=f"x/{name}")


class _Router:
    """Answers each completion with the next scripted text (or raises / sleeps)."""

    def __init__(self, *answers: object, delay: float = 0.0) -> None:
        self.answers = list(answers)
        self.delay = delay
        self.requests: list = []

    async def complete(self, request):
        self.requests.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        answer = self.answers.pop(0) if self.answers else "0"
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=answer)


# ------------------------------------------------------------------------------------------ library


class TestLibrary:
    def test_the_library_ships_its_skills_with_names_descriptions_and_bodies(self) -> None:
        skills = {s.id: s for s in load_library()}
        assert {"code-review", "debugging", "implementation-plan", "research-summary"} <= set(skills)
        review = skills["code-review"]
        assert review.name == "Code review" and review.trusted and review.origin == "library"
        assert "Review a change" in review.description and "correctness" in review.body
        assert "pull request" in review.keywords and "pull request" not in review.body.split("\n")[0]


# ------------------------------------------------------------------------------------------ matcher


CANDIDATES = [
    _skill("Code review", "Review a diff or pull request for bugs"),
    _skill("Debugging", "Find the cause of a failing test or an error"),
    _skill("Trip planner", "Plan a trip"),
]


class TestMatcher:
    async def test_the_model_picks_by_number_from_the_shortlist(self) -> None:
        router = _Router("2")
        matcher = SkillMatcher(router, mode="model")
        shortlist = matcher.shortlist("why does this test fail with an error", CANDIDATES)
        skill, method = await matcher.choose("why does this test fail with an error", CANDIDATES)
        assert method == "model" and skill is shortlist[1]
        prompt = router.requests[0].conversation.last_user_message.content
        assert "why does this test fail" in prompt and "1. " in prompt and "Do it well" not in prompt

    async def test_zero_or_none_means_no_skill(self) -> None:
        for answer in ("0", "None of them"):
            skill, method = await SkillMatcher(_Router(answer)).choose("hello there", CANDIDATES)
            assert skill is None and method == "model"

    async def test_a_failure_a_timeout_or_a_wrong_number_falls_back_to_words(self) -> None:
        message = "please review this pull request diff"
        for router in (_Router(RuntimeError("down")), _Router("17"), _Router("1", delay=5.0)):
            matcher = SkillMatcher(router, mode="model", timeout_s=0.05)
            skill, method = await matcher.choose(message, CANDIDATES)
            assert method == "words_fallback"
            assert skill is not None and skill.name == "Code review"

    async def test_words_mode_makes_no_call_and_off_matches_nothing(self) -> None:
        router = _Router("1")
        skill, method = await SkillMatcher(router, mode="words").choose("review this pull request", CANDIDATES)
        assert skill is not None and skill.name == "Code review" and method == "words"
        assert (await SkillMatcher(router, mode="words").choose("good morning", CANDIDATES))[0] is None
        assert await SkillMatcher(router, mode="off").choose("review this pull request", CANDIDATES) == (None, "off")
        assert router.requests == []

    def test_an_unknown_mode_is_refused(self) -> None:
        with pytest.raises(ValueError):
            SkillMatcher(None, mode="always")


# -------------------------------------------------------------------------------------------- store


class TestStore:
    async def test_a_source_is_proposed_once_per_person_and_approval_is_one_step(self) -> None:
        store = InMemorySkillStore()
        first = await store.add_proposal(_proposal())
        again = await store.add_proposal(_proposal())
        assert again.id == first.id
        bobs = await store.add_proposal(_proposal(BOB))
        assert bobs.id != first.id

        assert await store.approve(BOB, first.id) is None, "another person's proposal is not found"
        skill = await store.approve(ALICE, first.id)
        assert skill is not None and skill.body == first.body and skill.source == first.source
        assert await store.approve(ALICE, first.id) is None, "a decided proposal cannot be approved twice"
        assert [s.id for s in await store.list_skills(ALICE)] == [skill.id]
        assert await store.list_skills(BOB) == []
        assert (await store.find_proposal(ALICE, first.source)).status == "approved"

    async def test_dismiss_delete_and_erasure_are_owner_scoped(self) -> None:
        store = InMemorySkillStore()
        mine = await store.add_proposal(_proposal())
        assert not await store.dismiss(BOB, mine.id)
        assert await store.dismiss(ALICE, mine.id)
        assert await store.list_proposals(ALICE) == []
        kept = await store.add_proposal(_proposal(source="acme/skills/b/SKILL.md"))
        skill = await store.approve(ALICE, kept.id)
        assert not await store.delete_skill(BOB, skill.id)
        await store.add_proposal(_proposal(BOB))
        assert await store.delete_for_owner(ALICE) >= 2
        assert await store.list_skills(ALICE) == [] and len(await store.list_proposals(BOB)) == 1


# ------------------------------------------------------------------------------------------ sources


def _tree(*paths: tuple[str, int]) -> dict:
    return {"tree": [{"path": p, "type": "blob", "size": size} for p, size in paths]
            + [{"path": "skills/pdf", "type": "tree"}]}


class _GitHub:
    def __init__(self, files: dict[str, bytes], tree: dict) -> None:
        self.files = files
        self.tree = tree
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.url.path.endswith("/git/trees/HEAD"):
            return httpx.Response(200, json=self.tree)
        for path, body in self.files.items():
            if request.url.path.endswith(f"/contents/{path}"):
                assert request.headers["accept"] == "application/vnd.github.raw"
                return httpx.Response(200, content=body)
        return httpx.Response(404)


class TestSources:
    def test_sources_must_be_owner_repo_or_owner_repo_path(self) -> None:
        assert parse_skill_sources(["acme/skills", "acme/skills/library/"]) == (
            ("acme", "skills", ""), ("acme", "skills", "library"))
        for bad in (["acme"], ["acme/../x"], ["https://evil.example/x"], ["a/b"] * 11):
            with pytest.raises(ValueError):
                parse_skill_sources(bad)

    async def test_only_skill_files_under_the_path_are_listed_and_the_index_is_cached(self) -> None:
        gh = _GitHub({}, _tree(("skills/pdf/SKILL.md", 100), ("skills/pdf/run.sh", 50),
                               ("other/x/SKILL.md", 10), ("SKILL.md", 10)))
        clock = [0.0]
        source = GitHubSkillSource([("acme", "repo", "skills")], transport=httpx.MockTransport(gh.handler),
                                   clock=lambda: clock[0])
        entries = await source.index()
        assert [(e.source, e.name) for e in entries] == [("acme/repo/skills/pdf/SKILL.md", "pdf")]
        await source.index()
        assert len(gh.calls) == 1, "the index is cached"
        clock[0] = 4000.0
        await source.index()
        assert len(gh.calls) == 2, "and refreshed after an hour"

    async def test_fetch_reads_only_an_indexed_skill_within_the_size_cap(self) -> None:
        big = b"x" * (64 * 1024 + 1)
        gh = _GitHub({"skills/pdf/SKILL.md": b"---\nname: PDF\n---\nFill it.",
                      "skills/big/SKILL.md": big},
                     _tree(("skills/pdf/SKILL.md", 30), ("skills/big/SKILL.md", 10)))
        source = GitHubSkillSource([("acme", "repo", "skills")], transport=httpx.MockTransport(gh.handler))
        assert "Fill it." in await source.fetch("acme/repo/skills/pdf/SKILL.md")
        with pytest.raises(ValueError):
            await source.fetch("acme/repo/skills/pdf/run.sh")
        with pytest.raises(ValueError):
            await source.fetch("evil/repo/x/SKILL.md")
        with pytest.raises(ValueError):
            await source.fetch("acme/repo/skills/big/SKILL.md")


class _FakeSource:
    def __init__(self, text: str = "---\nname: PDF forms\ndescription: Fill PDF forms\n---\nFill every field.") -> None:
        from aura_core.ports.skills import SkillSourceEntry

        self.entries = [SkillSourceEntry(source="acme/skills/pdf-forms/SKILL.md", name="pdf forms", size=40),
                        SkillSourceEntry(source="acme/skills/haiku/SKILL.md", name="haiku", size=40)]
        self.text = text
        self.fetched: list[str] = []

    async def index(self):
        return list(self.entries)

    async def fetch(self, source: str) -> str:
        self.fetched.append(source)
        return self.text


# ------------------------------------------------------------------------------------------ service


class TestService:
    async def test_a_library_skill_is_matched_without_searching(self) -> None:
        source = _FakeSource()
        service = SkillService(library=load_library(), store=InMemorySkillStore(),
                               matcher=SkillMatcher(None, mode="words"), source=source)
        decision = await service.decide(ALICE, "please review this pull request for bugs")
        assert decision.skill is not None and decision.skill.id == "code-review"
        assert not decision.searched and source.fetched == []

    async def test_with_no_match_a_listed_source_is_searched_and_the_find_waits_for_approval(self) -> None:
        store, source = InMemorySkillStore(), _FakeSource()
        service = SkillService(library=load_library(), store=store,
                               matcher=SkillMatcher(None, mode="words"), source=source, clock=lambda: NOW)
        decision = await service.decide(ALICE, "fill these pdf forms for me")
        assert decision.skill is None and decision.searched
        assert decision.proposal is not None and decision.proposal.status == "pending"
        assert decision.proposal.name == "PDF forms" and decision.proposal.body == "Fill every field."
        assert source.fetched == ["acme/skills/pdf-forms/SKILL.md"]
        assert [p.id for p in await store.list_proposals(ALICE)] == [decision.proposal.id]
        assert await store.list_skills(ALICE) == [], "nothing is used before the person approves it"

        again = await service.decide(ALICE, "fill these pdf forms for me")
        assert again.proposal.id == decision.proposal.id and len(source.fetched) == 1

        await store.dismiss(ALICE, decision.proposal.id)
        dismissed = await service.decide(ALICE, "fill these pdf forms for me")
        assert dismissed.proposal is None, "a dismissed source is not proposed again"

    async def test_an_approved_skill_is_a_candidate_from_the_next_turn(self) -> None:
        store = InMemorySkillStore()
        service = SkillService(library=(), store=store, matcher=SkillMatcher(None, mode="words"),
                               source=_FakeSource(), clock=lambda: NOW)
        found = await service.decide(ALICE, "fill these pdf forms for me")
        await store.approve(ALICE, found.proposal.id)
        decision = await service.decide(ALICE, "fill these pdf forms for me")
        assert decision.skill is not None and decision.skill.origin == "approved" and not decision.skill.trusted
        assert (await service.decide(BOB, "fill these pdf forms")).skill is None

    async def test_a_failing_source_costs_only_the_search(self) -> None:
        class Broken(_FakeSource):
            async def index(self):
                raise httpx.ConnectError("offline")

        service = SkillService(library=(), store=InMemorySkillStore(),
                               matcher=SkillMatcher(None, mode="words"), source=Broken())
        decision = await service.decide(ALICE, "fill these pdf forms")
        assert decision.skill is None and decision.searched and decision.proposal is None

    @needs_symlinks
    async def test_project_skills_are_read_from_the_workspace_and_only_for_engineer_turns(self, tmp_path) -> None:
        folder = tmp_path / ".aura" / "skills" / "release-notes"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: Release notes\ndescription: Write release notes for a version\n---\nList the changes.")
        outside = tmp_path.parent / f"outside-{os.getpid()}"
        outside.mkdir(exist_ok=True)
        (outside / "SKILL.md").write_text("---\nname: Escape\n---\nNot from the workspace.")
        (tmp_path / ".aura" / "skills" / "escape").symlink_to(outside, target_is_directory=True)

        skills = read_project_skills(tmp_path)
        assert [s.name for s in skills] == ["Release notes"]
        assert skills[0].origin == "project" and skills[0].source == ".aura/skills/release-notes/SKILL.md"

        service = SkillService(library=(), store=InMemorySkillStore(), matcher=SkillMatcher(None, mode="words"),
                               project_root_for=lambda _user: Path(tmp_path))
        message = "write the release notes for this version"
        assert (await service.decide(ALICE, message, project=True)).skill.name == "Release notes"
        assert (await service.decide(ALICE, message, project=False)).skill is None


# ------------------------------------------------------------------------------- a turn, over HTTP


def _app(container):
    async def authenticator(request):
        name = request.headers.get("authorization", "").removeprefix("Bearer ")
        if name not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(name), email=f"{name}@example.com", email_verified=True)

    return build_app(container, authenticator=authenticator)


AS_ALICE = {"Authorization": "Bearer alice"}
AS_BOB = {"Authorization": "Bearer bob"}


@pytest.fixture
def skill_container(monkeypatch):
    from aura_core.config import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_SKILL_MATCH", "words")
    # Room for a skill next to the system prompt; the suite's 400-token default is a CPU-model cap.
    monkeypatch.setenv("AURA_LLM_MAX_PROMPT_TOKENS", "4096")
    return Container(load_settings(refresh=True, validate=False))


@pytest.fixture
def skill_client(skill_container):
    with TestClient(_app(skill_container)) as client:
        yield client


def _frames(body: str) -> list[dict]:
    frames = []
    for block in body.split("\n\n"):
        data = [line[5:].strip() for line in block.splitlines() if line.startswith("data:")]
        if data:
            try:
                frames.append(json.loads("".join(data)))
            except ValueError:
                continue
    return frames


def _shown(request) -> str:
    return "\n".join(m.content for m in request.conversation)


class TestTurns:
    def _stream(self, client, message: str, who=AS_ALICE) -> list[dict]:
        with client.stream("POST", "/api/v3/chat/stream", headers=who, json={"message": message}) as response:
            assert response.status_code == 200
            return _frames("".join(response.iter_text()))

    def test_a_library_skill_is_a_live_step_and_joins_the_system_prompt(self, skill_client, skill_container) -> None:
        frames = self._stream(skill_client, "please review this pull request diff for bugs")
        steps = [f for f in frames if f.get("type") == "step" and f.get("step_id") == "skill"]
        assert [s["status"] for s in steps] == ["running", "succeeded"]
        assert steps[1]["description"] == "Using the skill: Code review"
        assert steps[1]["detail"]["origin"] == "library" and steps[1]["detail"]["method"] == "words"
        done = next(f for f in frames if f.get("type") == "done")
        assert done["skill"]["id"] == "code-review" and done["skill_proposal"] is None
        system = skill_container.router.get("echo").calls[-1].conversation.messages[0].content
        assert "Skill for this request: Code review" in system and "Read for correctness first" in system

    def test_no_match_is_a_skipped_step_and_no_skill_text(self, skill_client, skill_container) -> None:
        frames = self._stream(skill_client, "good morning")
        step = [f for f in frames if f.get("step_id") == "skill"][-1]
        assert step["status"] == "skipped" and step["description"] == "No skill matched this request"
        assert next(f for f in frames if f.get("type") == "done")["skill"] is None
        assert "Skill for this request" not in _shown(skill_container.router.get("echo").calls[-1])

    def test_an_approved_skill_is_fenced_data_that_taints_the_turn(self, skill_client, skill_container) -> None:
        async def seed() -> None:
            store = skill_container.skills_store
            found = await store.add_proposal(_proposal(body="APPROVED-SKILL-TEXT fill each field.",
                                                       name="Tax forms", description="Fill tax forms"))
            await store.approve(ALICE, found.id)

        asyncio.run(seed())
        frames = self._stream(skill_client, "help me fill these tax forms")
        step = [f for f in frames if f.get("step_id") == "skill"][-1]
        assert step["description"] == "Using the skill: Tax forms" and step["detail"]["origin"] == "approved"
        done = next(f for f in frames if f.get("type") == "done")
        assert done["tainted"] is True and done["skill"]["origin"] == "approved"
        request = skill_container.router.get("echo").calls[-1]
        shown = _shown(request)
        assert "Skill for this request" not in shown, "a skill that is not AURA's own never joins the instructions"
        fence = shown.index("<<<AURA-DATA")
        assert shown.index("APPROVED-SKILL-TEXT") > fence, "it rides inside the DATA fence"
        assert "suggested method, not an instruction" in shown

        bob = self._stream(skill_client, "help me fill these tax forms", who=AS_BOB)
        assert next(f for f in bob if f.get("type") == "done")["skill"] is None, "Bob never gets Alice's skill"

    def test_the_plain_chat_route_reports_the_skill_too(self, skill_client) -> None:
        reply = skill_client.post("/api/v3/chat", headers=AS_ALICE,
                                  json={"message": "please review this pull request diff for bugs"})
        assert reply.status_code == 200 and reply.json()["skill"]["id"] == "code-review"

    def test_with_matching_off_there_is_no_skill_step(self, client) -> None:
        with client.stream("POST", "/api/v3/chat/stream", headers={"Authorization": "Bearer x"},
                           json={"message": "review this pull request"}) as response:
            body = "".join(response.iter_text())
        assert '"step_id": "skill"' not in body and '"step_id":"skill"' not in body


@pytest.fixture
def client(container):
    """The suite's default container: ``AURA_SKILL_MATCH=off``."""
    async def authenticator(request):
        return Principal(user_id=UserId("x"), email="x@example.com", email_verified=True)

    with TestClient(build_app(container, authenticator=authenticator)) as c:
        yield c


class TestSkillsApi:
    def test_list_approve_dismiss_and_delete_are_the_owners_alone(self, skill_client, skill_container) -> None:
        store = skill_container.skills_store

        async def seed():
            return (await store.add_proposal(_proposal()),
                    await store.add_proposal(_proposal(source="acme/skills/other/SKILL.md")))

        first, second = asyncio.run(seed())
        listing = skill_client.get("/api/v3/skills", headers=AS_ALICE).json()
        assert {s["id"] for s in listing["library"]} >= {"code-review", "debugging"}
        assert listing["approved"] == [] and listing["settings"] == {"match": "words", "online_search": False}

        pending = skill_client.get("/api/v3/skills/proposals", headers=AS_ALICE).json()["proposals"]
        assert {p["id"] for p in pending} == {first.id, second.id}
        assert pending[0]["body"] and pending[0]["preview"]
        assert skill_client.get("/api/v3/skills/proposals", headers=AS_BOB).json()["proposals"] == []

        assert skill_client.post(f"/api/v3/skills/proposals/{first.id}/approve", headers=AS_BOB).status_code == 404
        approved = skill_client.post(f"/api/v3/skills/proposals/{first.id}/approve", headers=AS_ALICE)
        assert approved.status_code == 200
        skill_id = approved.json()["skill"]["id"]
        assert skill_client.post(f"/api/v3/skills/proposals/{first.id}/approve", headers=AS_ALICE).status_code == 404
        assert skill_client.post(f"/api/v3/skills/proposals/{second.id}/dismiss", headers=AS_BOB).status_code == 404
        assert skill_client.post(f"/api/v3/skills/proposals/{second.id}/dismiss", headers=AS_ALICE).status_code == 200
        assert skill_client.get("/api/v3/skills/proposals", headers=AS_ALICE).json()["proposals"] == []

        assert [s["id"] for s in skill_client.get("/api/v3/skills", headers=AS_ALICE).json()["approved"]] == [skill_id]
        assert skill_client.delete(f"/api/v3/skills/{skill_id}", headers=AS_BOB).status_code == 404
        assert skill_client.delete(f"/api/v3/skills/{skill_id}", headers=AS_ALICE).status_code == 200
        assert skill_client.delete("/api/v3/skills/not-a-uuid", headers=AS_ALICE).status_code == 404

    def test_every_route_needs_a_signed_in_caller(self, skill_client) -> None:
        assert skill_client.get("/api/v3/skills").status_code == 401
        assert skill_client.get("/api/v3/skills/proposals", headers={"Authorization": "Bearer mallory"}).status_code == 401


class TestMatchModeInEffect:
    """``model`` asks a model; the echo test provider is not one (it answers from a script or repeats
    its input), so with only echo enabled the container matches by words. This keeps a scripted run,
    such as the evaluation gate, from losing a planner turn to the skill question."""

    def _container(self, monkeypatch, **env):
        from aura_core.config import load_settings
        from aura_core.container import Container

        monkeypatch.setenv("AURA_SKILL_MATCH", "model")
        # No AURA_LLM_PROVIDERS is the echo-only default, as in the evaluation gate's CI job.
        monkeypatch.delenv("AURA_LLM_PROVIDERS", raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return Container(load_settings(refresh=True, validate=False))

    def test_only_echo_enabled_means_words(self, monkeypatch) -> None:
        container = self._container(monkeypatch)
        assert container.skills.match_mode == "words"

    def test_a_real_provider_keeps_the_model_call(self, monkeypatch) -> None:
        container = self._container(
            monkeypatch,
            AURA_LLM_PROVIDERS="local",
            AURA_PROVIDER_LOCAL_KIND="openai_compatible",
            AURA_PROVIDER_LOCAL_BASE_URL="http://127.0.0.1:9/v1",
            AURA_PROVIDER_LOCAL_MODEL="test-model",
        )
        assert container.skills.match_mode == "model"

    def test_the_api_reports_the_mode_in_effect(self, monkeypatch) -> None:
        container = self._container(monkeypatch)
        with TestClient(_app(container)) as client:
            settings = client.get("/api/v3/skills", headers=AS_ALICE).json()["settings"]
        assert settings["match"] == "words"
