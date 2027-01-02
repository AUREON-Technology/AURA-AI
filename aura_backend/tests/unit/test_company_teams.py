"""One company in AURA (ADR-094): a connected system that belongs to a team.

The team decides who may use it -- its Owner and Admins, or everyone in it -- and nobody else can, a
Super Admin included. A turn for it is the team's turn: the team's documents and plan, no private
memory. Every request goes through the real gateway app and kernel on the in-memory substrate; the
Postgres half is ``tests/load/test_company_teams_postgres.py``.
"""

from __future__ import annotations

from typing import Any

import pytest

from aura_core.domain.companies import AccessChange, AccessPerson, Company, CompanyState, TeamAccess
from aura_core.domain.errors import ConflictError, NotFoundError, ValidationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.tenancy import Membership, WorkspaceRole
from tests.unit.test_blueprint_companies import USERS, enabled, world  # noqa: F401  (shared fixtures)

OWNER, ADMIN, MEMBER = WorkspaceRole.OWNER, WorkspaceRole.ADMIN, WorkspaceRole.MEMBER
PREVIEW = "/api/v3/admin/companies/{}/team/preview"
TEAM = "/api/v3/admin/companies/{}/team"

#: olga owns the VELVET team, adam is its Admin, mia a member; ann is only on velvet's email list.
PEOPLE = {
    "olga": ("User", "olga@velvet.example", True),
    "adam": ("User", "adam@velvet.example", True),
    "mia": ("User", "mia@velvet.example", True),
}


@pytest.fixture
def velvet(world, monkeypatch):  # noqa: F811
    """The shared world plus a VELVET team, not attached to anything yet."""
    for who, person in PEOPLE.items():
        monkeypatch.setitem(USERS, who, person)
    tenancy = world.container.tenancy

    async def make() -> str:
        team = await tenancy.create_team("olga", "VELVET", owner_email="olga@velvet.example")
        at = tenancy.clock.now()
        for who, role in (("adam", ADMIN), ("mia", MEMBER)):
            tenancy.store._members[(team.id, who)] = Membership(team.id, who, role, at, email=PEOPLE[who][1])
        return team.id

    world.team = world.client.portal.call(make)
    return world


def _attach(world: Any, team: str, access: str = "admins", slug: str = "velvet", who: str = "root"):  # noqa: F811
    seen = world.call(who, "get", PREVIEW.format(slug), params={"workspace_id": team, "access": access})
    assert seen.status_code == 200, seen.text
    return world.call(who, "put", TEAM.format(slug),
                      json={"workspace_id": team, "access": access, "seen": seen.json()["seen"]})


def _detach(world: Any, slug: str = "velvet"):  # noqa: F811
    seen = world.call("root", "get", PREVIEW.format(slug)).json()["seen"]
    return world.client.delete(TEAM.format(slug), headers={"x-who": "root"}, params={"seen": seen})


def _opens(world: Any, who: str, slug: str = "velvet") -> bool:  # noqa: F811
    response = world.call(who, "get", f"/api/v3/blueprint/{slug}/agents")
    assert response.status_code in (200, 404), response.text
    return response.status_code == 200


class TestTheModel:
    def test_the_original_project_cannot_belong_to_a_team_and_ids_are_checked(self) -> None:
        kwargs: dict = dict(name="x", state=CompanyState.ACTIVE, created_by="sa", created_at="2027-01-01T00:00:00+00:00")
        with pytest.raises(ValidationError):
            Company(id="p0", workspace_id="a" * 32, **kwargs)
        with pytest.raises(ValidationError):
            Company(id="velvet", workspace_id="not a workspace", **kwargs)

    def test_who_each_choice_lets_in(self) -> None:
        assert [TeamAccess.ADMINS.allows(r) for r in (OWNER, ADMIN, MEMBER)] == [True, True, False]
        assert all(TeamAccess.EVERYONE.allows(r) for r in (OWNER, ADMIN, MEMBER))

    def test_the_digest_follows_the_people_and_not_their_order(self) -> None:
        a, b = AccessPerson("a@x.co", OWNER, "a"), AccessPerson("b@x.co", ADMIN, "b")

        def digest(**people: Any) -> str:
            return AccessChange("velvet", "a" * 32, TeamAccess.ADMINS,
                                **{"keeps": (), "loses": (), "gains": (), **people}).digest

        assert digest(gains=(a, b)) == digest(gains=(b, a))
        assert len({digest(gains=(a, b)), digest(gains=(a,)), digest(keeps=(a, b)), digest(loses=(a, b))}) == 4


class TestWhoGetsIn:
    def test_attaching_lets_in_the_owner_and_admins_and_nobody_else(self, velvet) -> None:
        assert _opens(velvet, "ann") and _opens(velvet, "root") and not _opens(velvet, "olga")
        assert _attach(velvet, velvet.team).json() == {
            "company": "velvet", "workspace_id": velvet.team, "access": "admins"}
        assert {who: _opens(velvet, who) for who in ("olga", "adam", "mia", "ann", "bob", "zed", "root")} == {
            "olga": True, "adam": True, "mia": False,
            "ann": False,   # on the old email list, which no longer counts
            "bob": False, "zed": False,
            "root": False,  # a platform role opens nothing
        }
        assert _opens(velvet, "bob", "acme") and _opens(velvet, "root", "acme")  # another company is untouched

    def test_everyone_in_the_team_when_chosen_and_back_again(self, velvet) -> None:
        assert _attach(velvet, velvet.team, "everyone").status_code == 200
        assert _opens(velvet, "mia") and not _opens(velvet, "root")
        assert _attach(velvet, velvet.team, "admins").status_code == 200
        assert not _opens(velvet, "mia") and _opens(velvet, "adam")

    def test_every_refusal_is_the_same_404_on_every_route(self, velvet) -> None:
        _attach(velvet, velvet.team)
        refused = [velvet.call(who, method, f"/api/v3/blueprint/velvet/{path}", **kwargs)
                   for who in ("mia", "root", "zed")
                   for method, path, kwargs in (("get", "agents", {}), ("get", "tools", {}),
                                                ("post", "chat", {"json": {"message": "hi"}}),
                                                ("post", "chat/stream", {"json": {"message": "hi"}}))]
        refused.append(velvet.call("olga", "get", "/api/v3/blueprint/no-such/agents"))
        assert {r.status_code for r in refused} == {404} and len({r.text for r in refused}) == 1

    def test_a_member_who_leaves_or_changes_role_is_seen_on_the_next_request(self, velvet) -> None:
        _attach(velvet, velvet.team)
        tenancy = velvet.container.tenancy
        velvet.client.portal.call(tenancy.change_role, "olga", velvet.team, "mia", ADMIN)
        assert _opens(velvet, "mia")
        velvet.client.portal.call(tenancy.remove, "olga", velvet.team, "adam")
        assert not _opens(velvet, "adam")

    def test_staff_get_in_by_being_in_the_team_like_anyone_else(self, velvet) -> None:
        tenancy = velvet.container.tenancy
        tenancy.store._members[(velvet.team, "root")] = Membership(
            velvet.team, "root", ADMIN, tenancy.clock.now(), email="root@example.com")
        _attach(velvet, velvet.team)
        assert _opens(velvet, "root")

    def test_detaching_brings_the_email_list_back(self, velvet) -> None:
        _attach(velvet, velvet.team)
        assert _detach(velvet).json() == {"company": "velvet", "workspace_id": None, "access": "admins"}
        assert _opens(velvet, "ann") and _opens(velvet, "root") and not _opens(velvet, "olga")

    def test_deleting_the_team_switches_the_company_off_and_opens_it_to_nobody(self, velvet) -> None:
        _attach(velvet, velvet.team)
        velvet.client.portal.call(velvet.container.tenancy.delete_team, "olga", velvet.team)
        listed = {c["slug"]: c for c in velvet.call("root", "get", "/api/v3/admin/companies").json()["companies"]}
        assert listed["velvet"]["state"] == "disabled" and listed["velvet"]["workspace_id"] == velvet.team
        assert listed["velvet"]["team_name"] is None  # an id with no name: the team is gone
        assert not any(_opens(velvet, who) for who in ("olga", "adam", "ann", "root"))
        # switched on again it still opens to nobody: the old email list does not come back by itself
        velvet.call("root", "patch", "/api/v3/admin/companies/velvet", json={"enabled": True})
        assert not any(_opens(velvet, who) for who in ("olga", "adam", "ann", "root"))
        assert _detach(velvet).status_code == 200 and _opens(velvet, "ann")

    def test_a_company_that_cannot_be_switched_off_stops_the_delete(self, velvet, monkeypatch) -> None:
        _attach(velvet, velvet.team)
        tenancy = velvet.container.tenancy

        async def broken(*_args: Any) -> None:
            raise RuntimeError("database is down")

        monkeypatch.setattr(tenancy, "releasing", broken)
        with pytest.raises(RuntimeError):
            velvet.client.portal.call(tenancy.delete_team, "olga", velvet.team)
        assert velvet.client.portal.call(tenancy.store.get_workspace, velvet.team) is not None

    async def test_without_a_team_store_an_attached_company_opens_to_nobody(self, enabled) -> None:  # noqa: F811
        registry = enabled.companies
        await registry.create("velvet", "Velvet", by="sa@example.com")
        await enabled.company_store.set_team("velvet", "a" * 32, TeamAccess.EVERYONE)
        registry._teams = None
        with pytest.raises(NotFoundError):
            await registry.access("velvet", user_id="olga", email="", email_verified=True, super_admin=True)


class TestWhatATurnRunsAs:
    def _turn(self, world, monkeypatch, who: str, headers: dict | None = None) -> Any:  # noqa: F811
        seen: list[Any] = []
        real = world.container.kernel.run

        async def run(turn):
            seen.append(turn)
            return await real(turn)

        monkeypatch.setattr(world.container.kernel, "run", run)
        reply = world.client.post("/api/v3/blueprint/velvet/chat", json={"message": "hello", "use_tools": False},
                                  headers={"x-who": who, **(headers or {})})
        assert reply.status_code == 200, reply.text
        return seen[0]

    def test_it_is_the_teams_turn_with_no_private_memory(self, velvet, monkeypatch) -> None:
        _attach(velvet, velvet.team)
        turn = self._turn(velvet, monkeypatch, "olga")
        assert turn.user_id == UserId("olga")
        assert turn.knowledge_owner.value != "olga" and velvet.team in turn.knowledge_owner.value
        assert turn.use_memory is False
        assert "project:velvet" in turn.capabilities

    def test_the_companys_team_wins_over_the_workspace_the_request_names(self, velvet, monkeypatch) -> None:
        _attach(velvet, velvet.team)
        other = velvet.client.portal.call(velvet.container.tenancy.create_team, "olga", "Other")
        turn = self._turn(velvet, monkeypatch, "olga", {"X-Aura-Workspace": other.id})
        assert velvet.team in turn.knowledge_owner.value and other.id not in turn.knowledge_owner.value

    def test_a_company_with_no_team_runs_as_the_person_as_before(self, velvet, monkeypatch) -> None:
        turn = self._turn(velvet, monkeypatch, "ann")
        assert turn.knowledge_owner in (None, UserId("ann")) and turn.use_memory is True

    def test_on_the_team_plan_the_teams_allowance_is_spent(self, velvet, monkeypatch) -> None:
        _attach(velvet, velvet.team)
        plans = velvet.container.plans
        velvet.client.portal.call(lambda: plans.set_plan("root@example.com", velvet.team, "team", 5))
        self._turn(velvet, monkeypatch, "olga")
        row = velvet.call("root", "get", f"/api/v3/admin/teams/{velvet.team}").json()["team"]
        assert row["plan"] == "team" and row["messages_used"] == 1 and row["messages_allowed"] > 0


class TestChangingIt:
    def test_the_preview_says_who_keeps_loses_and_gains_and_changes_nothing(self, velvet) -> None:
        velvet.call("root", "put", "/api/v3/admin/companies/velvet/members/olga@velvet.example")
        shown = velvet.call("root", "get", PREVIEW.format("velvet"), params={"workspace_id": velvet.team}).json()
        emails = {k: sorted(p["email"] for p in shown[k]) for k in ("keeps", "loses", "gains")}
        assert emails == {"keeps": ["olga@velvet.example"],
                          "loses": ["ann@velvet.example", "eve@velvet.example"],
                          "gains": ["adam@velvet.example"]}
        assert shown["you_before"] is True and shown["you_after"] is False
        assert [p["role"] for p in shown["keeps"]] == ["owner"]
        assert _opens(velvet, "ann") and not _opens(velvet, "adam")

    def test_a_list_that_moved_since_it_was_shown_is_refused_and_nothing_changes(self, velvet) -> None:
        seen = velvet.call("root", "get", PREVIEW.format("velvet"), params={"workspace_id": velvet.team}).json()["seen"]
        velvet.client.portal.call(velvet.container.tenancy.change_role, "olga", velvet.team, "mia", ADMIN)
        late = velvet.call("root", "put", TEAM.format("velvet"),
                           json={"workspace_id": velvet.team, "access": "admins", "seen": seen})
        assert late.status_code == 409 and late.json()["details"]["reason"] == "people_changed"
        assert _opens(velvet, "ann") and not _opens(velvet, "olga")

    def test_what_was_shown_for_one_choice_does_not_confirm_another(self, velvet) -> None:
        seen = velvet.call("root", "get", PREVIEW.format("velvet"), params={"workspace_id": velvet.team}).json()["seen"]
        wider = velvet.call("root", "put", TEAM.format("velvet"),
                            json={"workspace_id": velvet.team, "access": "everyone", "seen": seen})
        assert wider.status_code == 409 and not _opens(velvet, "mia")

    def test_one_team_has_one_company_and_the_original_project_has_none(self, velvet) -> None:
        _attach(velvet, velvet.team)
        taken = velvet.call("root", "get", PREVIEW.format("acme"), params={"workspace_id": velvet.team})
        assert taken.status_code == 409 and taken.json()["details"]["company"] == "velvet"
        legacy = velvet.call("root", "get", PREVIEW.format("p0"), params={"workspace_id": velvet.team})
        assert legacy.status_code == 422

    def test_a_personal_workspace_or_an_unknown_one_is_not_a_team(self, velvet) -> None:
        personal = velvet.client.portal.call(velvet.container.tenancy.ensure_personal, "olga")
        for workspace_id in (personal.id, "0" * 32):
            response = velvet.call("root", "get", PREVIEW.format("velvet"), params={"workspace_id": workspace_id})
            assert response.status_code == 404, response.text

    def test_the_email_list_of_an_attached_company_is_closed(self, velvet) -> None:
        _attach(velvet, velvet.team)
        added = velvet.call("root", "put", "/api/v3/admin/companies/velvet/members/new@velvet.example")
        assert added.status_code == 409 and added.json()["details"]["reason"] == "attached_to_team"
        assert len(velvet.call("root", "get", "/api/v3/admin/companies/velvet/members").json()["members"]) == 2

    def test_renaming_or_switching_a_company_keeps_its_team(self, velvet) -> None:
        _attach(velvet, velvet.team, "everyone")
        velvet.call("root", "patch", "/api/v3/admin/companies/velvet", json={"name": "VELVET Group", "enabled": False})
        back = velvet.call("root", "patch", "/api/v3/admin/companies/velvet", json={"enabled": True}).json()["company"]
        assert (back["workspace_id"], back["team_access"]) == (velvet.team, "everyone")
        shown = velvet.call("root", "get", "/api/v3/admin/companies/velvet").json()["company"]
        assert (shown["team_name"], shown["email_list"]) == ("VELVET", 2)
        listed = {c["slug"]: c for c in velvet.call("root", "get", "/api/v3/admin/companies").json()["companies"]}
        assert (listed["acme"]["team_name"], listed["acme"]["email_list"]) == (None, 1)

    async def test_every_change_is_in_the_audit_log_with_counts_and_no_addresses(self, velvet) -> None:
        _attach(velvet, velvet.team)
        _detach(velvet)
        [attach] = await velvet.container.audit.query(action="adaptation.company.team_attach")
        [detach] = await velvet.container.audit.query(action="adaptation.company.team_detach")
        assert attach.actor == detach.actor == "root@example.com"
        assert attach.detail["loses"] == 2 and attach.detail["gains"] == 2 and attach.detail["workspace_id"] == velvet.team
        assert "velvet.example" not in repr(attach.detail) + repr(detach.detail)

    def test_only_a_super_admin(self, velvet) -> None:
        for who in ("olga", "zed"):
            assert velvet.call(who, "get", "/api/v3/admin/teams").status_code == 403
            assert velvet.call(who, "get", f"/api/v3/admin/teams/{velvet.team}").status_code == 403
            assert velvet.call(who, "get", PREVIEW.format("velvet")).status_code == 403
            assert velvet.call(who, "put", TEAM.format("velvet"),
                               json={"workspace_id": velvet.team, "seen": "x"}).status_code == 403
            assert velvet.client.delete(TEAM.format("velvet"), headers={"x-who": who},
                                        params={"seen": "x"}).status_code == 403
        assert velvet.client.get("/api/v3/admin/teams").status_code == 401


class TestTheTeamsList:
    def test_a_team_with_its_owner_plan_people_and_system(self, velvet) -> None:
        _attach(velvet, velvet.team)
        listed = velvet.call("root", "get", "/api/v3/admin/teams").json()
        [row] = listed["teams"]
        assert listed["next"] is None
        assert row["name"] == "VELVET" and row["owner_email"] == "olga@velvet.example" and row["members"] == 3
        assert row["system"] == {"slug": "velvet", "name": "Velvet", "state": "active", "access": "admins"}
        # Free does not pool messages over a team: each person's own allowance pays
        assert row["plan"] == "free" and row["messages_used"] is None and row["messages_allowed"] is None
        assert row["subscription"] is None and row["over_seats"] is False

    def test_search_and_pages(self, velvet) -> None:
        for name in ("One", "Two"):
            velvet.client.portal.call(velvet.container.tenancy.create_team, "zed", name)
        page = velvet.call("root", "get", "/api/v3/admin/teams", params={"limit": 2}).json()
        rest = velvet.call("root", "get", "/api/v3/admin/teams", params={"limit": 2, "after": page["next"]}).json()
        assert len(page["teams"]) == 2 and len(rest["teams"]) == 1 and rest["next"] is None
        found = velvet.call("root", "get", "/api/v3/admin/teams", params={"search": "olga@"}).json()["teams"]
        assert [t["name"] for t in found] == ["VELVET"]

    def test_one_team_says_who_may_use_the_system(self, velvet) -> None:
        before = velvet.call("root", "get", f"/api/v3/admin/teams/{velvet.team}").json()
        assert {m["may_use_system"] for m in before["members"]} == {None}
        _attach(velvet, velvet.team)
        after = velvet.call("root", "get", f"/api/v3/admin/teams/{velvet.team}").json()
        assert {m["user_id"]: m["may_use_system"] for m in after["members"]} == {"olga": True, "adam": True, "mia": False}
        assert {"free", "team"} <= {p["id"] for p in after["plans"]}
        assert all("team" in p["workspace_kinds"] for p in after["plans"])
        personal = velvet.client.portal.call(velvet.container.tenancy.ensure_personal, "olga")
        assert velvet.call("root", "get", f"/api/v3/admin/teams/{personal.id}").status_code == 404

    def test_more_people_than_seats_is_flagged(self, velvet) -> None:
        tenancy = velvet.container.tenancy
        for n in range(4):
            tenancy.store._members[(velvet.team, f"x{n}")] = Membership(velvet.team, f"x{n}", MEMBER, tenancy.clock.now())
        [row] = velvet.call("root", "get", "/api/v3/admin/teams").json()["teams"]
        assert row["members"] == 7 and row["over_seats"] is True


def test_the_list_works_and_attaching_says_why_not_without_the_adaptation_layer(container) -> None:
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app

    async def root(_request: Any) -> Principal:
        return Principal(user_id=UserId("root"), email="root@example.com", role="SuperAdmin", capabilities=())

    assert container.companies is None
    with TestClient(build_app(container, authenticator=root)) as client:
        assert client.get("/api/v3/admin/teams").json() == {"teams": [], "next": None}
        assert client.get(PREVIEW.format("velvet")).status_code in (403, 404, 409, 501, 503)


async def test_two_teams_cannot_share_a_company_in_the_store(enabled) -> None:  # noqa: F811
    registry, store = enabled.companies, enabled.company_store
    for slug in ("velvet", "acme"):
        await registry.create(slug, slug, by="sa@example.com")
    await store.set_team("velvet", "a" * 32, TeamAccess.ADMINS)
    with pytest.raises(ConflictError):
        await store.set_team("acme", "a" * 32, TeamAccess.ADMINS)
    await store.set_team("velvet", "a" * 32, TeamAccess.EVERYONE)  # its own team again: fine
    with pytest.raises(NotFoundError):
        await store.set_team("nope", None, TeamAccess.ADMINS)
