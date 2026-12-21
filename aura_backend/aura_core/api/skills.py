"""A person's skills (ADR-076): AURA's library, the skills they approved, and the ones found in the
operator's listed sources waiting for their approval.

- ``GET  /skills``                          -- the library (with its group, agents and Arabic
  text) and the person's approved skills
- ``GET  /skills/proposals``                -- skills found online, waiting (full text included)
- ``POST /skills/proposals/{id}/approve``   -- keep it; used from the next turn on, as text only
- ``POST /skills/proposals/{id}/dismiss``   -- drop it; that source is not proposed again
- ``DELETE /skills/{id}``                   -- remove an approved skill

Everything is owner-scoped: another person's id answers 404, the same as one that does not exist.
A service key has no skills of its own. Approving stores the text the person saw; nothing is
fetched again and nothing a skill mentions is ever fetched or run.

No ``from __future__ import annotations``: the request models are built inside the register
function, and FastAPI must see their real types.
"""

from typing import Any, Callable

from ..domain.errors import AuthorizationError, NotFoundError, RateLimitedError
from ..domain.skills import is_skill_id

__all__ = ["register_skill_routes"]

WRITES_PER_MINUTE = 30


def register_skill_routes(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
) -> None:
    from ..security.rate_limit import SlidingWindowRateLimiter
    from ..skills import load_library

    store = container.skills_store
    limiter = SlidingWindowRateLimiter(container.state_backend, policies=(), metrics=getattr(container, "metrics", None))

    def person_only(caller: Any) -> Any:
        if caller.is_service:
            raise AuthorizationError("a service key has no skills of its own")
        return caller.user_id

    async def write_budget(caller: Any) -> None:
        decision = await limiter.check_limit(key=str(caller.user_id), scope="skill_write", limit=WRITES_PER_MINUTE)
        if not decision.allowed:
            raise RateLimitedError("too many skill changes; try again in a minute", retry_after=decision.retry_after_s)

    def settings_view() -> dict[str, Any]:
        cfg = container.settings.skills
        service = getattr(container, "skills", None)
        match = service.match_mode if service is not None else "off"
        return {"match": match, "online_search": bool(cfg.sources)}

    @router.get("/skills")
    async def list_skills(caller: Any = Depends(principal)) -> Any:
        user = person_only(caller)
        # ``group``, ``agents``, ``name_ar`` and ``description_ar`` were added on 2026-12-21; an
        # older app reads the first five fields only. ``agents`` empty means any agent.
        library = [
            {"id": s.id, "name": s.name, "description": s.description, "origin": "library", "source": s.source,
             "group": s.group or "everyday", "agents": list(s.agents),
             "name_ar": s.name_ar, "description_ar": s.description_ar}
            for s in load_library()
        ]
        approved = [s.as_dict() for s in await store.list_skills(user)]
        return JSONResponse(content={"library": library, "approved": approved, "settings": settings_view()})

    @router.get("/skills/proposals")
    async def list_proposals(caller: Any = Depends(principal)) -> Any:
        user = person_only(caller)
        rows = await store.list_proposals(user, status="pending")
        return JSONResponse(content={"proposals": [p.as_dict() for p in rows]})

    @router.post("/skills/proposals/{proposal_id}/approve", dependencies=idempotent)
    async def approve_proposal(proposal_id: str, caller: Any = Depends(principal)) -> Any:
        user = person_only(caller)
        await write_budget(caller)
        skill = await store.approve(user, proposal_id) if is_skill_id(proposal_id) else None
        if skill is None:
            raise NotFoundError("no pending skill with that id", details={"proposal_id": proposal_id})
        return JSONResponse(content={"approved": True, "skill": skill.as_dict()})

    @router.post("/skills/proposals/{proposal_id}/dismiss", dependencies=idempotent)
    async def dismiss_proposal(proposal_id: str, caller: Any = Depends(principal)) -> Any:
        user = person_only(caller)
        await write_budget(caller)
        if not (is_skill_id(proposal_id) and await store.dismiss(user, proposal_id)):
            raise NotFoundError("no pending skill with that id", details={"proposal_id": proposal_id})
        return JSONResponse(content={"dismissed": True, "id": proposal_id})

    @router.delete("/skills/{skill_id}", dependencies=idempotent)
    async def delete_skill(skill_id: str, caller: Any = Depends(principal)) -> Any:
        user = person_only(caller)
        await write_budget(caller)
        if not (is_skill_id(skill_id) and await store.delete_skill(user, skill_id)):
            raise NotFoundError("skill not found", details={"skill_id": skill_id})
        return JSONResponse(content={"deleted": True, "id": skill_id})
