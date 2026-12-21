"""The built-in skill library (2026-12-21, docs/plans/built-in-skills_plan.md): 32 skills with an
Arabic name and description, a browsing group, and the agents each one is for; matching that only
offers a turn the skills that fit its agent; and a skill the person picks for a message."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from aura_core.adapters.skills import InMemorySkillStore
from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain.identifiers import UserId
from aura_core.domain.skills import Skill
from aura_core.skills import SkillMatcher, SkillService, load_library
from aura_core.skills.library import parse_skill
from aura_core.skills.matcher import SHORTLIST

from .test_skill_matching import AS_ALICE, _app, _frames, _proposal

ALICE = UserId("alice")
GROUPS = {"everyday", "research", "code", "planning", "money", "decisions", "health", "product"}
NEW = {
    "writing-editing", "email-drafting", "meeting-notes", "document-summary", "translate-en-ar",
    "marketing-copy", "slide-outline", "cv-cover-letter", "study-helper", "contract-summary",
    "fact-check", "market-scan", "paper-reader", "sql-helper", "data-analysis", "write-tests",
    "refactor-safely", "explain-code", "docs-readme", "weekly-plan", "project-plan", "monthly-budget",
    "spending-review", "decision-matrix", "business-plan", "risk-check", "doctor-visit-prep", "product-spec",
}


class TestTheLibrary:
    def test_it_ships_the_four_old_and_twenty_eight_new_skills(self) -> None:
        ids = {s.id for s in load_library()}
        assert {"code-review", "debugging", "implementation-plan", "research-summary"} | NEW == ids

    def test_every_skill_has_arabic_text_a_group_and_stays_short(self) -> None:
        for skill in load_library():
            assert skill.name_ar and skill.description_ar, skill.id
            assert skill.group in GROUPS, skill.id
            # A library skill joins the system prompt of every turn it matches, Free's 40,000
            # tokens a day included: keep each one a short method, not a manual.
            assert len(skill.body.split()) <= 220, skill.id
            assert skill.keywords and skill.description, skill.id

    def test_every_named_agent_exists_and_the_old_four_stay_open_to_all(self) -> None:
        registry = build_default_agent_registry()
        for skill in load_library():
            for agent in skill.agents:
                assert agent in registry, (skill.id, agent)
        by_id = {s.id: s for s in load_library()}
        for old in ("code-review", "debugging", "implementation-plan", "research-summary"):
            assert by_id[old].agents == ()
        assert by_id["monthly-budget"].agents[0] == "finance_advisor"
        assert all(by_id[i].agents == () for i in NEW if by_id[i].group == "everyday")

    def test_the_finance_skills_never_ask_for_the_web(self) -> None:
        by_id = {s.id: s for s in load_library()}
        for skill_id in ("monthly-budget", "spending-review"):
            body = " ".join(by_id[skill_id].body.lower().split())
            assert "do not look anything up online" in body and "approval" in body

    def test_only_a_library_skill_may_name_agents_a_group_or_arabic_text(self) -> None:
        text = "---\nname: X\nname_ar: س\ndescription: d\ngroup: money\nagents: [finance_advisor]\n---\nBody."
        library = parse_skill(text, id="x", origin="library")
        approved = parse_skill(text, id="x", origin="approved")
        assert library.agents == ("finance_advisor",) and library.group == "money" and library.name_ar == "س"
        assert approved.agents == () and approved.group == "" and approved.name_ar == ""


class TestMatching:
    def test_the_shortlist_is_twelve(self) -> None:
        assert SHORTLIST == 12
        assert len(SkillMatcher(None).shortlist("review my code", load_library())) == 12

    def test_common_words_never_pick_a_skill_on_their_own(self) -> None:
        matcher = SkillMatcher(None, mode="words")
        for message in ("write me a poem about the sea", "hello and how are you", "please help me"):
            assert matcher.by_words(message, load_library()) is None, message

    def test_typical_requests_find_their_skill_by_words(self) -> None:
        matcher = SkillMatcher(None, mode="words")
        expected = {
            "can you write a reply to this email": "email-drafting",
            "turn this transcript into meeting notes": "meeting-notes",
            "plan my week please": "weekly-plan",
            "write a sql query to count users by month": "sql-helper",
            "ترجم الكلام ده بالإنجليزي": "translate-en-ar",
            "اعمل لي ميزانية للشهر": "monthly-budget",
        }
        for message, skill_id in expected.items():
            picked = matcher.by_words(message, load_library())
            assert picked is not None and picked.id == skill_id, message

    def test_the_model_sees_the_arabic_name_beside_the_english(self) -> None:
        from aura_core.skills.matcher import _listing_name

        skill = next(s for s in load_library() if s.id == "meeting-notes")
        assert _listing_name(skill) == "Meeting notes (ملاحظات الاجتماع)"


class TestService:
    def _service(self, store=None) -> SkillService:
        return SkillService(library=load_library(), store=store or InMemorySkillStore(),
                            matcher=SkillMatcher(None, mode="words"))

    async def test_a_turn_sees_only_the_skills_that_fit_its_agent(self) -> None:
        service = self._service()
        coding = {s.id for s in await service.candidates(ALICE, project=False, agent="coding_agent")}
        assert "sql-helper" in coding and "monthly-budget" not in coding and "email-drafting" in coding
        assert "code-review" in coding
        everyone = {s.id for s in await service.candidates(ALICE, project=False, agent=None)}
        assert everyone == {s.id for s in load_library()}
        decision = await service.decide(ALICE, "make a monthly budget for me", agent="coding_agent")
        assert decision.skill is None or decision.skill.id != "monthly-budget"

    async def test_a_picked_skill_is_used_as_it_is(self) -> None:
        service = self._service()
        decision = await service.decide(ALICE, "good morning", agent="coding_agent", pinned="monthly-budget")
        assert decision.method == "picked" and decision.skill.id == "monthly-budget"

    async def test_a_picked_approved_skill_must_be_the_persons_own(self) -> None:
        store = InMemorySkillStore()
        found = await store.add_proposal(_proposal(name="Tax forms", description="Fill tax forms"))
        approved = await store.approve(ALICE, found.id)
        service = self._service(store)
        mine = await service.decide(ALICE, "good morning", pinned=approved.id)
        assert mine.method == "picked" and mine.skill.origin == "approved"
        bobs = await service.decide(UserId("bob"), "good morning", pinned=approved.id)
        assert bobs.method != "picked" and bobs.skill is None

    async def test_an_unknown_pick_falls_back_to_matching(self) -> None:
        decision = await self._service().decide(ALICE, "please review this pull request", pinned="no-such-skill")
        assert decision.method == "words" and decision.skill.id == "code-review"

    def test_fits_agent(self) -> None:
        open_skill = Skill(id="a", name="A", description="", body="b", origin="library")
        scoped = Skill(id="b", name="B", description="", body="b", origin="library", agents=("analyst",))
        assert open_skill.fits_agent("coding_agent") and scoped.fits_agent("analyst")
        assert not scoped.fits_agent("coding_agent") and scoped.fits_agent(None)


@pytest.fixture
def skill_container(monkeypatch):
    from aura_core.config import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_SKILL_MATCH", "words")
    monkeypatch.setenv("AURA_LLM_MAX_PROMPT_TOKENS", "4096")
    return Container(load_settings(refresh=True, validate=False))


@pytest.fixture
def skill_client(skill_container):
    with TestClient(_app(skill_container)) as client:
        yield client


class TestOverHttp:
    def _done(self, client, body: dict) -> tuple[list[dict], dict]:
        with client.stream("POST", "/api/v3/chat/stream", headers=AS_ALICE, json=body) as response:
            assert response.status_code == 200, response.read()
            frames = _frames("".join(response.iter_text()))
        return frames, next(f for f in frames if f.get("type") == "done")

    def test_a_picked_skill_moves_the_turn_to_its_agent_and_says_so(self, skill_client, skill_container) -> None:
        frames, done = self._done(skill_client, {"message": "good morning", "agent": "auto",
                                                 "skill_id": "monthly-budget"})
        step = [f for f in frames if f.get("step_id") == "skill"][-1]
        assert step["description"] == "Using the skill: Monthly budget (you picked it)"
        assert step["detail"]["method"] == "picked" and step["detail"]["name_ar"] == "ميزانية الشهر"
        assert done["skill"]["id"] == "monthly-budget" and done["resolved_agent"] == "finance_advisor"
        system = skill_container.router.get("echo").calls[-1].conversation.messages[0].content
        assert "Skill for this request: Monthly budget" in system

    def test_a_picked_skill_for_any_agent_keeps_the_chosen_agent(self, skill_client) -> None:
        _, done = self._done(skill_client, {"message": "hi", "agent": "decision_agent",
                                            "skill_id": "email-drafting"})
        assert done["resolved_agent"] == "decision_agent" and done["skill"]["id"] == "email-drafting"

    def test_a_bad_skill_id_is_a_bad_request(self, skill_client) -> None:
        reply = skill_client.post("/api/v3/chat", headers=AS_ALICE, json={"message": "hi", "skill_id": "../x y"})
        assert reply.status_code == 422

    def test_the_list_carries_group_agents_and_arabic_text(self, skill_client) -> None:
        library = skill_client.get("/api/v3/skills", headers=AS_ALICE).json()["library"]
        assert len(library) == 32
        budget = next(s for s in library if s["id"] == "monthly-budget")
        assert budget["group"] == "money" and budget["agents"][0] == "finance_advisor"
        assert budget["name_ar"] == "ميزانية الشهر" and budget["description_ar"]
        review = next(s for s in library if s["id"] == "code-review")
        assert review["agents"] == [] and json.dumps(review)
